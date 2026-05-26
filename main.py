"""
PSRAG Assistant Main Entry Point
================================
Starts the Odoo 19.0 PSRAG Assistant or the Code Agent.

Usage:
    python3 ai_psrag/main.py --agent assistant "How do I migrate company_id?"
    python3 ai_psrag/main.py --agent code "Add a field to res.partner"
"""

import argparse
import sys
from pathlib import Path

# Add project root to sys.path to allow absolute imports from ai_psrag
sys.path.insert(0, str(Path(__file__).parent.parent))

from ai_psrag.agents.psrag_assistant import PsragAssistant
from ai_psrag.agents.code_agent import CodeAgent

def main():
    parser = argparse.ArgumentParser(description="PSRAG Assistant for Odoo 19.0")
    parser.add_argument("question", nargs="?", help="The question or instruction for the agent")
    parser.add_argument("--agent", choices=["assistant", "code"], default="assistant", 
                        help="Which agent should be used?")
    parser.add_argument("--interactive", "-i", action="store_true", help="Enable interactive chat mode")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable verbose logging")
    
    args = parser.parse_args()

    try:
        if args.agent == "assistant":
            agent = PsragAssistant(verbose=args.verbose)
            if args.interactive or not args.question:
                print("\n--- PSRAG Assistant (Interactive Mode) ---")
                print("Type 'exit' or 'quit' to end the session.")
                while True:
                    q = input("\nQuestion > ").strip()
                    if q.lower() in ["exit", "quit", "q"]: 
                        break
                    if not q: 
                        continue
                    
                    print("\nAssistant:")
                    for chunk in agent.stream(q):
                        print(chunk, end="", flush=True)
                    print()
            else:
                print(f"\nQuestion: {args.question}\n")
                print("Assistant:")
                response = agent.ask(args.question)
                print(response)

        elif args.agent == "code":
            agent = CodeAgent(verbose=args.verbose)
            if args.interactive or not args.question:
                agent.interactive()
            else:
                agent.ask(args.question)
                
    except KeyboardInterrupt:
        print("\n\nSession ended by user.")
    except Exception as e:
        print(f"\nAn error occurred: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
