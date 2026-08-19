"""CLI: python main.py "your question"

Streams each node as it fires so you can see the routing, grading and retry loops.
"""

import sys
import uuid

from agentic_rag.graph import graph


def ask(question: str, show_trace: bool = True) -> dict:
    config = {
        "configurable": {"thread_id": str(uuid.uuid4())},
        # Hard stop on runaway loops. Raises GraphRecursionError if hit.
        "recursion_limit": 75,  # 4 steps × ~12 nodes/step + overhead
    }
    final = {}
    for chunk in graph.stream({"question": question}, config, stream_mode="updates"):
        for node, update in chunk.items():
            if show_trace:
                for line in update.get("trace", []):
                    print(f"  [{node}] {line}")
            final.update(update)
    return final


def main() -> None:
    question = " ".join(sys.argv[1:]) or input("Question: ")
    print(f"\nQ: {question}\n")
    result = ask(question)
    print("\n" + "=" * 60)
    print(result.get("answer", "(no answer)"))
    print("=" * 60)
    print(f"grounded={result.get('grounded')} "
          f"evidence={len(result.get('evidence', []))} passages")


if __name__ == "__main__":
    main()
