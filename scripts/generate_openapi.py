import json
from pathlib import Path
from brainmarks.main import create_app

def generate():
    app = create_app()
    spec = app.openapi()
    out_path = Path(__file__).parent.parent / "openapi.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2)
    print(f"Generated {out_path}")

if __name__ == "__main__":
    generate()
