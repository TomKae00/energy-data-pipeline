# Roadmap – Energy Data Pipeline

## 🎯 Vision

Provide a simple, robust pipeline to:
- fetch European energy data
- align and process it
- explore and visualize it
- export it for further use (e.g. PyPSA)

Target users:
- technical users (CLI)
- non-technical users (Streamlit app)

---

## 🧭 Core Principles

- Clear separation of responsibilities
- Minimal but robust architecture
- Intermediate data = cache, not permanent storage
- Reproducible and transparent workflows
- Easy to use for non-Python users

---

## 🚀 Development Phases

### Phase 1 – Stabilization (current)
- [x] Basic CLI workflow (fetch, align, plot)
- [x] Plot validation & error handling
- [ ] Cleanup command (`cli.py clean`)
- [ ] Cache strategy (manual + TTL)

---

### Phase 2 – Storage & Cache Management
- [ ] Introduce `storage/` module
- [ ] Implement TTL-based cleanup
- [ ] Improve file organization and naming
- [ ] Optional: size-based cleanup

---

### Phase 3 – Structure & Reusability
- [ ] Introduce `models/` (dataclasses)
- [ ] Add `services/` layer (shared logic for CLI + app)
- [ ] Reduce duplication between CLI and app
- [ ] Improve dataset abstraction

---

### Phase 4 – User Experience
- [ ] Improve Streamlit app usability
- [ ] Add presets (common workflows)
- [ ] Improve error messages and feedback
- [ ] Simplify setup process

---

### Phase 5 – Integration & Scaling
- [ ] PyPSA-ready exports
- [ ] Incremental updates (avoid full re-fetch)
- [ ] Performance improvements
- [ ] Optional automation (scheduled runs)

---

## 🔁 Workflow Goal

```text
fetch → align → explore → plot → export