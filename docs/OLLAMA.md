# Using Ollama (free AI on your own computer)

Ollama runs AI models on your computer. No account, no API key, no per-use cost.
Your marketing data never leaves your machine.

**Honest limits:** small models write weaker text than paid services, the first
answer after a pause is slow (the model loads), and a computer with 8 GB RAM or
less may struggle. Always read the output before using it.

## Windows setup
1. Download the installer from https://ollama.com/download and install it.
2. Open Command Prompt and check: `ollama --version`
3. Download a small model (about 2 GB): `ollama pull llama3.2:3b`
4. Test it: `ollama run llama3.2:3b "Say hello in one sentence"` (type `/bye` to leave)
5. Check the server is up: open http://127.0.0.1:11434 in a browser. It says "Ollama is running".

## Connect it to the project
In `backend\.env` set:

    LLM_CHAIN=ollama/llama3.2:3b,mock/mock-free

The second entry is the fallback: if Ollama is off or fails, the placeholder is
used and the task still finishes (its text says "MOCK OUTPUT").
To use Ollama only, write `LLM_CHAIN=ollama/llama3.2:3b`; a failed call then
retries and the task can end as `failed`.

Restart the server (Ctrl + C, then `uvicorn app.main:app --reload`).

## Check that it really works
Run one task, not all of them: `POST .../tasks/{task_id}/run`. A real answer has
no "MOCK OUTPUT" in it. `GET .../ai-usage` then shows provider `ollama`, real
token counts and cost 0.

## Optional settings in `.env`
| Setting | Default | Meaning |
|---|---|---|
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Where Ollama listens |
| `OLLAMA_TIMEOUT_SECONDS` | 300 | How long to wait for one answer |
| `OLLAMA_MAX_OUTPUT_TOKENS` | 700 | Longest answer; lower is faster |

## Problems
| Message in the task's `error` | Meaning |
|---|---|
| Ollama is not reachable. Is it running? | Start the Ollama app |
| Ollama does not have the model ... | Run the `ollama pull` command shown |
| Ollama took too long to answer | Use a smaller model, or raise `OLLAMA_TIMEOUT_SECONDS` |

## What is tested
Automated tests use a fake Ollama server (correct requests, token counts, error
handling, fallback). They do not prove the quality of any real model.
