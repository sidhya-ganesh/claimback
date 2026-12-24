import json
import os
from dotenv import load_dotenv
from groq import Groq

load_dotenv()
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
MODEL = "openai/gpt-oss-20b"
MAX_TOOL_ROUNDS = 5

# fake data for now; real shipments come next week
SHIPMENTS = {
    "123": {"status": "damaged", "mailing_date": "2026-11-20", "insured": True, "value": 85.00},
    "456": {"status": "delivered", "mailing_date": "2026-12-01", "insured": False, "value": 40.00},
}

def lookup_shipment(shipment_id):
    s = SHIPMENTS.get(shipment_id.strip())
    if s:
        return {"found": True, "shipment": s}
    return {"found": False, "message": f"No shipment with ID '{shipment_id}' was found."}

TOOLS = [{
    "type": "function",
    "function": {
        "name": "lookup_shipment",
        "description": ("Looks up a shipment by its ID and returns its status, mailing date, "
                        "whether it was insured, and its declared value. Use this whenever "
                        "the user mentions a shipment ID."),
        "parameters": {
            "type": "object",
            "properties": {"shipment_id": {"type": "string", "description": "The shipment ID, e.g. '123'"}},
            "required": ["shipment_id"],
        },
    },
}]

SYSTEM = ("You help online sellers check their shipments. For any question about a specific "
          "shipment, call lookup_shipment first and never guess shipment details. "
          "If a shipment isn't found, say so plainly.")

def run_agent(question):
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": question}]

    for _ in range(MAX_TOOL_ROUNDS):
        response = client.chat.completions.create(
            model=MODEL, messages=messages, tools=TOOLS, temperature=0)
        msg = response.choices[0].message

        #if msg has no tool_calls, it's the final answer -> return msg.content
        if not msg.tool_calls:
            return msg.content

        #append the assistant's message (msg) to messages FIRST
        messages.append(msg)

        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments)
            print(f"  -> tool call: {tc.function.name}({args})")
            result = lookup_shipment(**args)
            #append the tool result:
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})

    return "I couldn't finish checking this shipment. Please review it manually."

if __name__ == "__main__":
    for q in ["Was shipment 123 damaged, and when was it mailed?",
              "Can you check shipment 999?",
              "What's 2 + 2?"]:
        print("\nQ:", q)
        print("A:", run_agent(q))