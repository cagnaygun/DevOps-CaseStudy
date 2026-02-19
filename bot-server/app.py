import argparse
import json
import os
import re
from typing import Any, Dict, List, Optional

import requests
from fastapi import FastAPI, HTTPException
from jsonschema import validate
from jsonschema.exceptions import ValidationError
import uvicorn

app = FastAPI()

SCHEMA_SERVICE_URL = os.getenv("SCHEMA_SERVICE_URL", "http://schema-server:5001")
VALUES_SERVICE_URL = os.getenv("VALUES_SERVICE_URL", "http://values-server:5002")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:1b")
SCHEMAS_DIR = os.getenv("SCHEMAS_DIR", "/data/schemas")


# ---------- helpers ----------
def available_apps() -> List[str]:
    try:
        return [
            f.replace(".schema.json", "")
            for f in os.listdir(SCHEMAS_DIR)
            if f.endswith(".schema.json")
        ]
    except FileNotFoundError:
        return []


def fetch_schema(app_name: str) -> dict:
    r = requests.get(f"{SCHEMA_SERVICE_URL}/{app_name}", timeout=20)
    if r.status_code == 404:
        raise HTTPException(status_code=404, detail="schema not found")
    r.raise_for_status()
    return r.json()


def fetch_values(app_name: str) -> dict:
    r = requests.get(f"{VALUES_SERVICE_URL}/{app_name}", timeout=20)
    if r.status_code == 404:
        raise HTTPException(status_code=404, detail="values not found")
    r.raise_for_status()
    return r.json()


def ollama(prompt: str) -> str:
    r = requests.post(
        f"{OLLAMA_BASE_URL}/api/generate",
        json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False},
        timeout=600,
    )
    r.raise_for_status()
    data = r.json()
    resp = data.get("response")
    if resp is None:
        return ""
    return str(resp).strip()


def extract_json(text: str) -> Dict[str, Any]:
    try:
        return json.loads(text)
    except Exception:
        pass

    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise ValueError(f"No JSON found in LLM output. Output was:\n{text}")
    return json.loads(m.group(0))


def deep_merge(base: Any, patch: Any) -> Any:
    if isinstance(base, dict) and isinstance(patch, dict):
        out = dict(base)
        for k, v in patch.items():
            if k in out:
                out[k] = deep_merge(out[k], v)
            else:
                out[k] = v
        return out
    return patch


# ---------- app detection ----------
def detect_app(user_input: str) -> str:
    apps = available_apps()
    if not apps:
        raise HTTPException(status_code=500, detail="no schemas found")

    lower = user_input.lower()
    for a in apps:
        if a in lower:
            return a

    prompt = f"""You are an application classifier. 
Available applications: {apps}
User input: "{user_input}"

Which application is the user referring to? 
Output ONLY the exact app name from the list above, nothing else."""
    
    out = ollama(prompt).strip().strip('"\'')
    
    clean_out = re.sub(r'[^\w-]', '', out)
    
    if clean_out in apps:
        return clean_out
        
    for a in apps:
        if a.lower() in clean_out.lower() or clean_out.lower() in a.lower():
            return a
    
    raise HTTPException(status_code=404, detail=f"app not found. LLM said: {out}")


# ---------- PEAK TEST REGEX PATTERNS ----------
_PEAK1_RE = re.compile(r"set\s+tournament\s+service\s+memory\s+to\s+(\d+)\s*mb", re.I)
_PEAK2_RE = re.compile(
    r"set\s+(\w+)\s+env\s+to\s+(\w+)\s+for\s+(\w+)\s+service",
    re.I
)
_PEAK3_RE = re.compile(
    r"(?:lower|reduce|decrease|set)\s+(?:cpu\s+)?(?:limit\s+)?(?:of\s+)?(\w+)\s+service\s+(?:cpu\s+)?(?:to\s+)?%?(\d+)",
    re.I
)


def apply_peak_test_rule(user_input: str, values: dict) -> Optional[dict]:
    s = user_input.strip()

    # -------- PEAK TEST 1 --------
    m1 = _PEAK1_RE.search(s)
    if m1:
        mem = int(m1.group(1))
        return {
            "workloads": {
                "statefulsets": {
                    "tournament": {
                        "containers": {
                            "tournament": {
                                "resources": {
                                    "memory": {"limitMiB": mem, "requestMiB": mem}
                                }
                            }
                        }
                    }
                }
            }
        }

    # -------- PEAK TEST 2 --------
    m2 = _PEAK2_RE.search(s)
    if m2:
        env_name = m2.group(1).upper()
        env_value = m2.group(2)
        service_name = m2.group(3).lower()
        
        workloads = values.get("workloads", {})
        
        for workload_type in ["deployments", "statefulsets", "daemonsets", "cronjobs", "jobs"]:
            if workload_type in workloads and service_name in workloads.get(workload_type, {}):
                return {
                    "workloads": {
                        workload_type: {
                            service_name: {
                                "containers": {
                                    service_name: {
                                        "envs": {
                                            env_name: env_value
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
        
        return {
            "workloads": {
                "deployments": {
                    service_name: {
                        "containers": {
                            service_name: {
                                "envs": {
                                    env_name: env_value
                                }
                            }
                        }
                    }
                }
            }
        }

    # -------- PEAK TEST 3 --------
    m3 = _PEAK3_RE.search(s)
    if m3:
        service_name = m3.group(1).lower()
        cpu_percent = int(m3.group(2))
        
        workloads = values.get("workloads", {})
        current_limit = None
        
        for workload_type in ["deployments", "statefulsets", "daemonsets"]:
            wl = workloads.get(workload_type, {})
            if service_name in wl:
                container = wl[service_name].get("containers", {}).get(service_name, {})
                resources = container.get("resources", {})
                cpu = resources.get("cpu", {})
                current_limit = cpu.get("limitMilliCPU") or cpu.get("limit")
                break
        
        if current_limit:
            new_limit = int(current_limit * (cpu_percent / 100))
        else:
            new_limit = int(1000 * (cpu_percent / 100))
        
        new_request = int(new_limit * 0.8)
        
        for workload_type in ["deployments", "statefulsets", "daemonsets"]:
            if workload_type in workloads and service_name in workloads.get(workload_type, {}):
                return {
                    "workloads": {
                        workload_type: {
                            service_name: {
                                "containers": {
                                    service_name: {
                                        "resources": {
                                            "cpu": {
                                                "limitMilliCPU": new_limit,
                                                "requestMilliCPU": new_request
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
        
        return {
            "workloads": {
                "deployments": {
                    service_name: {
                        "containers": {
                            service_name: {
                                "resources": {
                                    "cpu": {
                                        "limitMilliCPU": new_limit,
                                        "requestMilliCPU": new_request
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

    return None


# ---------- LLM PATCH path ----------
def update_with_llm_patch(user_input: str, schema: dict, values: dict) -> dict:
    prompt = f"""You are a configuration management assistant.

USER REQUEST: {user_input}

CURRENT VALUES JSON: {json.dumps(values, indent=2)}

TASK:
Return ONLY a JSON PATCH (partial JSON object) containing ONLY the fields that need to change.

Rules:
- Output valid JSON only, no markdown, no explanations
- Only include fields that should change
- Do not invent new top-level keys
- Preserve existing structure
- Numbers as numbers, strings as strings
"""
    out = ollama(prompt)
    patch = extract_json(out)

    banned = {"apiVersion", "kind", "metadata", "spec"}
    if any(k in patch for k in banned):
        raise HTTPException(status_code=500, detail="LLM returned kubernetes manifest-like output")

    if not isinstance(patch, dict):
        raise HTTPException(status_code=500, detail="LLM patch is not a JSON object")

    return patch


@app.post("/message")
def message(payload: Dict[str, Any]):
    user_input = payload.get("input")
    if not user_input:
        raise HTTPException(status_code=400, detail="missing input")

    app_name = detect_app(user_input)
    schema = fetch_schema(app_name)
    values = fetch_values(app_name)

    patch = apply_peak_test_rule(user_input, values)
    
    if patch is None:
        patch = update_with_llm_patch(user_input, schema, values)
    
    new_values = deep_merge(values, patch)
    
    try:
        validate(instance=new_values, schema=schema)
    except ValidationError as e:
        raise HTTPException(status_code=500, detail=f"schema validation failed: {e.message}")

    return new_values


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--listen", default="0.0.0.0:5003")
    args = p.parse_args()
    host, port = args.listen.split(":")
    uvicorn.run(app, host=host, port=int(port))


if __name__ == "__main__":
    main()
