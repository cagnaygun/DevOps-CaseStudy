import argparse
import json
import os

from fastapi import FastAPI, HTTPException
import uvicorn

app = FastAPI()
SCHEMA_DIR = "/data/schemas"

@app.get("/healthz")
def healthz():
    return {"ok": True}

@app.get("/{app_name}")
def get_schema(app_name: str):
    path = os.path.join(SCHEMA_DIR, f"{app_name}.schema.json")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="schema not found")

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def main():
    global SCHEMA_DIR
    p = argparse.ArgumentParser()
    p.add_argument("--schema-dir", default="/data/schemas")
    p.add_argument("--listen", default="0.0.0.0:5001")
    args = p.parse_args()

    SCHEMA_DIR = args.schema_dir
    host, port = args.listen.split(":")
    uvicorn.run(app, host=host, port=int(port))

if __name__ == "__main__":
    main()
