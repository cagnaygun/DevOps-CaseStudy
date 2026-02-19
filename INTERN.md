# Design Decisions & Implementation Notes

## 1. Why llama3.2:1b Was Chosen

**Requirements:** Local, lightweight, sufficient for structured JSON generation.

**Decision:** llama3.2:1b via Ollama.

**Reasoning:**
- **Size:** ~1.3GB, fits standard laptops
- **Speed:** Fast inference on CPU (no GPU needed)
- **Task fit:** 1B params sufficient for deterministic config updates
- **Privacy:** Zero external API calls, fully air-gapped

**Trade-off:** Limited reasoning for complex requests → mitigated by regex-first architecture.

---

## 2. System Implementation & Structure

### Service Separation
Three independent services, each with single responsibility:

| Service | Port | Responsibility |
|---------|------|---------------|
| Schema Service | 5001 | Serves JSON schemas (validation rules) |
| Values Service | 5002 | Serves current configuration values |
| Bot Service | 5003 | Processes natural language, orchestrates LLM |

**Why separation?**
- Independent scaling (schema rarely changes, values frequently accessed)
- Clear boundaries for testing
- Failure isolation

### Data Flow Architecture
cat >> INTERN.md << 'EOF'

---

## 3. How Services Communicate

### Synchronous HTTP
All inter-service communication uses synchronous HTTP requests:

```python
# Bot Service fetches data
schema = requests.get(f"{SCHEMA_SERVICE_URL}/{app_name}", timeout=20)
values = requests.get(f"{VALUES_SERVICE_URL}/{app_name}", timeout=20)
cat >> INTERN.md << 'EOF'

---

## Reasoning & Trade-offs

### Regex vs LLM
| Approach | Pros | Cons | Decision |
|----------|------|------|----------|
| Pure LLM | Flexible, natural | Slow, hallucination risk, non-deterministic |--> Rejected |
| Regex-first | Fast, reliable, deterministic | Requires code changes for new patterns |--> Chosen |
| Hybrid (current) | Best of both | More complex implementation |--> Final |

### Synchronous vs Async
- **Chosen:** Synchronous for simplicity
- **Trade-off:** Request blocking during LLM inference
- **Mitigation:** Regex path is default (no blocking)

### File-based vs Database
- **Chosen:** JSON files for values/schemas
- **Trade-off:** No concurrent write handling
- **Mitigation:** Read-only mounts in production, version controlled

### Small vs Large LLM
- **Chosen:** llama3.2:1b (1B params)
- **Trade-off:** Limited reasoning capability
- **Mitigation:** Regex handles common cases; LLM only for edge cases

---

## Future Improvements

1. **Async processing:** Queue-based LLM calls for complex requests
2. **Caching:** Redis for schema/values to reduce I/O
3. **Fuzzy matching:** Levenshtein distance for typo-tolerant app detection
4. **Metrics:** Prometheus endpoint for latency/throughput monitoring
5. **Config history:** Git-based versioning for audit trails
