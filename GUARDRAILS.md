# AI guardrails

The shared policy lives in `backend/app/llm/guardrails.py`. It runs locally and uses no API keys or hosted validators. Groq, Gemini, and explicitly approved Tavily searches continue to use their existing provider accounts and quota controls.

| Boundary | Enforcement |
| --- | --- |
| User input | FastAPI and Pydantic validate shape and size. The shared policy normalizes Unicode, rejects recognized instruction injection patterns and strips detectable sensitive values before downstream processing. Invalid request responses omit the submitted value. |
| Untrusted context | The LLM router checks RSS titles, source labels, and descriptions before clipping and serializing them. Retrieved text and conversation excerpts follow the same policy. Matching injection text is replaced with a visible placeholder while source indexes remain stable. Assistant excerpts also pass through the policy. |
| Privacy | Presidio's local credit card and phone recognizers run without a downloaded language model. Custom patterns cover common provider secrets, labelled credentials, private keys, JWTs, email addresses, and US-style SSNs. Input values are redacted and model outputs with matches are rejected. Assistant citation links with detected sensitive data are withheld. |
| Tavily | Enable web research, type the exact query in the dedicated field, and select **Approve query and send**. The API rejects a web request without an approved query. The graph first checks collected evidence and sends the exact approved string only when it needs more evidence. Conversation history and generated search terms have no authority over the outbound query. The fixed HTTPS route, quota, no-redirect policy, deadline, and response byte limit apply even with approval. |
| Model output | The router uses the existing strict Pydantic schemas, then calls a local validator that returns the standard Guardrails AI `PassResult` and `FailResult` types. It rejects detected privacy leaks, raw URLs, and injection instructions. It checks evidence index bounds, inline citation membership, and existing batch coverage rules before caching or returning the result. |
| Tool use | Deterministic LangGraph transitions, fixed provider adapters, loopback and Origin checks, the local client marker, owner scoping, and quota reservation remain in force. Retrieved content and model output cannot select or execute tools. |

## Compatibility

- The backend and Docker image use Python 3.13. LLM Guard 0.3.16 declares Python 3.10–3.12 support. The current deployment uses deterministic injection checks in its place. An LLM Guard classifier is not bundled. [LLM Guard release metadata](https://pypi.org/project/llm-guard/0.3.16/)
- Presidio Analyzer 2.2.366 supports Python 3.13. The application calls its selected recognizers directly with locally packaged dependencies. It does not load a named-entity model. [Presidio release metadata](https://pypi.org/project/presidio-analyzer/2.2.366/)
- The local output validator uses `guardrails-ai-types` 0.5.0. The full Guardrails AI runtime, Hub, and remote re-asks are outside this integration. [Guardrails AI validator types](https://pypi.org/project/guardrails-ai-types/0.5.0/)

## Verification and limitations

Run `python -m pytest -s tests/test_guardrails.py` from `backend/` to reproduce the measurements. On Windows with Python 3.13, a run of 1,400 warm input checks measured 0.381 ms at p95 with 0 of 8 benign fixtures blocked and 0 of 6 malicious fixtures missed. Repeating the same labelled cases measures latency and excludes network calls, model inference, and startup. The small fixture counts cannot establish a production error rate. Tests also exercise normalized malicious RSS, pre-provider input rejection, secret redaction, output rejection, citation bounds, invalid output structure, scanner failure, and the exact Tavily request body.

The rules can miss paraphrased, multilingual, or encoded injections and unknown credential formats. A legitimate security-news quotation that matches an injection rule can be withheld. Arbitrary project names and other confidential phrases can evade pattern detection, so use the query preview to verify the exact outbound words. Credit-card and phone recognizers can confuse some long numeric identifiers with personal data. Citation validation verifies source references, while factual support still depends on the cited article and the quality of the synthesis.

Existing feed and database records are not rewritten by these boundary checks. Stored assistant history is filtered on read, and newly submitted questions are sanitized before storage. Existing provider-key provisioning and raw public feed storage are separate from this change. Guardrail errors expose generic messages, and the quota ledger records only task names, fixed failure reasons, token counts, and timing.
