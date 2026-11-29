"""Lists the model ids your Groq key can actually use and checks the ones configured in the code.
python -m lexeval.check_models   (needs GROQ_API_KEY and network)"""
from .llm import client
import os
CONFIGURED = [os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
              *[m.strip() for m in os.environ.get("GROQ_FALLBACK_MODELS", "").split(",") if m.strip()]]   # same variables the app reads
def main():
    live = {m.id for m in client().models.list().data}
    for m in CONFIGURED: print(("OK       " if m in live else "NOT FOUND"), m)
    print("\nAvailable:\n  " + "\n  ".join(sorted(live)))
if __name__ == "__main__":
    main()
