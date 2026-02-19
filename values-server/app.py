import argparse
import json
import os

from fastapi import FastAPI, HTTPException
import uvicorn

app = FastAPI()
VALUES_DIR = "/data/values"

@app.get("/healthz")
def healthz():
    return {"ok": True}

@app.get("/{app_name}")
def get_values(app_name: str):
    path = os.path.join(VALUES_DIR, f"{app_name}.value.json")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="values not found")

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def main():
    global VALUES_DIR
    p = argparse.ArgumentParser()
    # README'de arg ismi --schema-dir diye geçiyor (values için de), ona uyuyoruz
    p.add_argument("--schema-dir", default="/data/values")
    p.add_argument("--listen", default="0.0.0.0:5002")
    args = p.parse_args()

    VALUES_DIR = args.schema_dir
    host, port = args.listen.split(":")
    uvicorn.run(app, host=host, port=int(port))

if __name__ == "__main__":
    main()
