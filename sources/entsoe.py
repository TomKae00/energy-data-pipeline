"""ENTSO-E Transparency Platform adapter.

Calls the REST API directly, handles XML parsing, chunking, rate limiting,
and exponential backoff.
"""

import logging
import time
from io import BytesIO

import pandas as pd
import requests
from lxml import etree

from utils.config import get_domain, get_entsoe_api_key
from utils.time import chunk_date_range

logger = logging.getLogger("energy_data.sources.entsoe")

BASE_URL = "https://web-api.tp.entsoe.eu/api"

# ENTSO-E PSR type codes -> human-readable names
PSR_TYPE_MAP = {
    "B01": "Biomass",
    "B02": "Fossil Brown coal/Lignite",
    "B03": "Fossil Coal-derived gas",
    "B04": "Fossil Gas",
    "B05": "Fossil Hard coal",
    "B06": "Fossil Oil",
    "B07": "Fossil Oil shale",
    "B08": "Fossil Peat",
    "B09": "Geothermal",
    "B10": "Hydro Pumped Storage",
    "B11": "Hydro Run-of-river and poundage",
    "B12": "Hydro Water Reservoir",
    "B13": "Marine",
    "B14": "Nuclear",
    "B15": "Other renewable",
    "B16": "Solar",
    "B17": "Waste",
    "B18": "Wind Offshore",
    "B19": "Wind Onshore",
    "B20": "Other",
}

# XML namespace
NS = {"ns": "urn:iec62325.351:tc57wg16:451-6:generationloaddocument:3:0"}
# Some document types use different namespaces; we'll detect dynamically.

# Rate limiting: max ~400 req/min → ~150ms between requests
_last_request_time = 0.0
MIN_REQUEST_INTERVAL = 0.15  # seconds


def _rate_limit() -> None:
    """Enforce minimum interval between requests."""
    global _last_request_time
    elapsed = time.time() - _last_request_time
    if elapsed < MIN_REQUEST_INTERVAL:
        time.sleep(MIN_REQUEST_INTERVAL - elapsed)
    _last_request_time = time.time()


def _api_request(params: dict, api_key: str, max_retries: int = 5) -> bytes | None:
    """Make a single API request with retry and exponential backoff.

    Returns raw XML bytes, or None for empty/404 responses.
    """
    params["securityToken"] = api_key
    backoff = 1.0

    for attempt in range(max_retries):
        _rate_limit()
        try:
            resp = requests.get(BASE_URL, params=params, timeout=120)

            if resp.status_code == 200:
                return resp.content

            if resp.status_code == 400:
                # Often means "no data for this combination"
                if b"No matching data found" in resp.content:
                    logger.debug("No data found (400) for params %s", params)
                    return None
                logger.warning("API 400 error: %s", resp.content[:500])
                return None

            if resp.status_code in (429, 500, 502, 503, 504):
                logger.warning(
                    "API %d on attempt %d/%d, retrying in %.1fs",
                    resp.status_code, attempt + 1, max_retries, backoff,
                )
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)
                continue

            logger.error("API unexpected status %d: %s", resp.status_code, resp.content[:500])
            return None

        except requests.RequestException as e:
            logger.warning("Request error on attempt %d/%d: %s", attempt + 1, max_retries, e)
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)

    logger.error("Max retries exceeded for params %s", params)
    return None


def _detect_namespace(root: etree._Element) -> dict[str, str]:
    """Detect the XML namespace from the root element."""
    tag = root.tag
    if "{" in tag:
        ns_uri = tag.split("}")[0].lstrip("{")
        return {"ns": ns_uri}
    return {}


def _parse_timeseries_generic(xml_bytes: bytes) -> list[dict]:
    """Parse ENTSO-E XML into a list of TimeSeries records.

    Each record contains metadata + a list of (timestamp, value) points.
    Works for most document types that follow the TimeSeries → Period → Point structure.
    """
    root = etree.parse(BytesIO(xml_bytes)).getroot()
    ns = _detect_namespace(root)

    results = []

    for ts in root.findall(".//ns:TimeSeries", ns):
        meta = {}

        # Extract common metadata fields
        for field in [
            "mRID", "businessType", "objectAggregation",
            "inBiddingZone_Domain.mRID", "outBiddingZone_Domain.mRID",
            "in_Domain.mRID", "out_Domain.mRID",
            "quantity_Measure_Unit.name", "currency_Unit.name",
            "price_Measure_Unit.name", "curveType",
        ]:
            el = ts.find(f"ns:{field}", ns)
            if el is not None:
                meta[field] = el.text

        # PSR type (for generation data)
        mkt_psr = ts.find("ns:MktPSRType", ns)
        if mkt_psr is not None:
            psr_el = mkt_psr.find("ns:psrType", ns)
            if psr_el is not None:
                meta["psrType"] = psr_el.text

        for period in ts.findall("ns:Period", ns):
            resolution_el = period.find("ns:resolution", ns)
            resolution = resolution_el.text if resolution_el is not None else None

            time_interval = period.find("ns:timeInterval", ns)
            if time_interval is None:
                continue
            start_el = time_interval.find("ns:start", ns)
            if start_el is None:
                continue
            period_start = pd.Timestamp(start_el.text)

            # Determine step duration from resolution
            step = _resolution_to_timedelta(resolution)

            for point in period.findall("ns:Point", ns):
                pos_el = point.find("ns:position", ns)
                if pos_el is None:
                    continue
                position = int(pos_el.text)

                timestamp = period_start + step * (position - 1)

                record = {**meta, "utc_timestamp": timestamp}

                # Extract value fields
                qty_el = point.find("ns:quantity", ns)
                if qty_el is not None:
                    record["value"] = float(qty_el.text)

                price_amount = point.find("ns:price.amount", ns)
                if price_amount is not None:
                    record["price"] = float(price_amount.text)

                results.append(record)

    return results


def _resolution_to_timedelta(resolution: str | None) -> pd.Timedelta:
    """Convert ISO 8601 duration to pandas Timedelta."""
    if resolution is None:
        return pd.Timedelta(hours=1)
    mapping = {
        "PT15M": pd.Timedelta(minutes=15),
        "PT30M": pd.Timedelta(minutes=30),
        "PT60M": pd.Timedelta(hours=1),
        "P1D": pd.Timedelta(days=1),
        "P7D": pd.Timedelta(weeks=1),
        "P1M": pd.Timedelta(days=30),
        "P1Y": pd.Timedelta(days=365),
    }
    return mapping.get(resolution, pd.Timedelta(hours=1))


def _build_params(
    ds_meta: dict,
    start: pd.Timestamp,
    end: pd.Timestamp,
    area: str | None = None,
    area_from: str | None = None,
    area_to: str | None = None,
) -> dict:
    """Build query parameters for an ENTSO-E API call."""
    params = {
        "documentType": ds_meta["document_type"],
        "periodStart": start.strftime("%Y%m%d%H00"),
        "periodEnd": end.strftime("%Y%m%d%H00"),
    }

    if ds_meta.get("process_type"):
        params["processType"] = ds_meta["process_type"]

    if ds_meta.get("cross_border"):
        if area_from and area_to:
            params["in_Domain"] = get_domain(area_from)
            params["out_Domain"] = get_domain(area_to)
    elif area:
        domain = get_domain(area)
        doc_type = ds_meta["document_type"]

        if doc_type in ("A65",):
            # Load documents use outBiddingZone_Domain
            params["outBiddingZone_Domain"] = domain
        elif doc_type in ("A75", "A68"):
            # Generation documents use in_Domain
            params["in_Domain"] = domain
        elif doc_type in ("A44",):
            # Price documents use in_Domain and out_Domain (same zone)
            params["in_Domain"] = domain
            params["out_Domain"] = domain
        else:
            params["in_Domain"] = domain

    return params


def _records_to_dataframe(records: list[dict], ds_key: str, ds_meta: dict) -> pd.DataFrame:
    """Convert parsed records to a clean DataFrame.

    Handles pivoting for generation-per-type data.
    """
    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)
    df["utc_timestamp"] = pd.to_datetime(df["utc_timestamp"], utc=True)

    doc_type = ds_meta["document_type"]

    if doc_type in ("A75", "A68") and "psrType" in df.columns:
        # Generation data: pivot PSR types into columns
        df["psr_name"] = df["psrType"].map(PSR_TYPE_MAP).fillna(df["psrType"])
        value_col = "value" if "value" in df.columns else "price"
        pivot = df.pivot_table(
            index="utc_timestamp",
            columns="psr_name",
            values=value_col,
            aggfunc="mean",
        )
        pivot.index.name = "utc_timestamp"
        return pivot

    if doc_type == "A44":
        # Price data: just need timestamp + price
        value_col = "price" if "price" in df.columns else "value"
        result = df[["utc_timestamp", value_col]].copy()
        result = result.rename(columns={value_col: "price"})
        result = result.set_index("utc_timestamp")
        result = result[~result.index.duplicated(keep="last")]
        return result

    # Default: timestamp + value
    value_col = "value" if "value" in df.columns else ("price" if "price" in df.columns else None)
    if value_col is None:
        df = df.set_index("utc_timestamp")
        return df

    result = df[["utc_timestamp", value_col]].copy()
    result = result.set_index("utc_timestamp")
    result = result[~result.index.duplicated(keep="last")]
    return result


def fetch(
    config: dict,
    ds_key: str,
    ds_meta: dict,
    start: pd.Timestamp,
    end: pd.Timestamp,
    area: str | None = None,
    area_from: str | None = None,
    area_to: str | None = None,
) -> pd.DataFrame | None:
    """Fetch a dataset from ENTSO-E for a date range, handling chunking.

    Returns a DataFrame with utc_timestamp index, or None on failure.
    """
    api_key = get_entsoe_api_key(config)
    chunks = chunk_date_range(start, end, max_days=365)

    all_records: list[dict] = []

    for chunk_start, chunk_end in chunks:
        params = _build_params(ds_meta, chunk_start, chunk_end, area, area_from, area_to)
        logger.debug("ENTSO-E request: %s", params)

        xml_bytes = _api_request(params, api_key)
        if xml_bytes is None:
            continue

        records = _parse_timeseries_generic(xml_bytes)
        all_records.extend(records)

    df = _records_to_dataframe(all_records, ds_key, ds_meta)
    return df
