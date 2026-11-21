"""A terminal conversation. History lasts until reset or exit."""

from config import get_api_key

from openai import OpenAI, APIConnectionError, APIStatusError

from chat_once import answer_once


def main():
    if not get_api_key():
        print("Add OPENAI_API_KEY to the project .env file first.")
        return

    # Each run owns a separate list: no shared or saved conversation history.
    history = []
    print("Live Haven property chat. Type /reset to start fresh or /quit to exit.")
    with OpenAI(api_key=get_api_key(), max_retries=0, timeout=60.0) as client:
        while True:
            try:
                message = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nGoodbye!")
                break
            if message.lower() == "/quit":
                print("Goodbye!")
                break
            if message.lower() == "/reset":
                history.clear()
                print("Conversation cleared. What home are you looking for?")
                continue
            if not message:
                continue

            try:
                print("Assistant:", answer_once(client, message, history))
            except APIConnectionError:
                print("Connection failed. Your earlier conversation is kept; resend your message.")
            except APIStatusError as error:
                print(f"API request failed: HTTP {error.status_code}; code: {error.code}.")
                print("Your earlier conversation is kept. Resolve the error, then resend your message.")


if __name__ == "__main__":
    main()
