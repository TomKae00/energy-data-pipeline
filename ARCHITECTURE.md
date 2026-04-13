
---

# 📄 `ARCHITECTURE.md`

```markdown
# Architecture – Energy Data Pipeline

## 🧱 Overview

The project follows a modular pipeline structure:

```text
CLI / App
   ↓
Services (future)
   ↓
Processing / Plotting / Sources
   ↓
Storage (files)

sources/        # API fetch logic
processing/     # align + derive
plotting/       # visualization
utils/          # helpers
cli.py          # CLI interface
app.py          # Streamlit interface
