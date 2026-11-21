"""Make one small API request to check local setup and model access."""

from config import get_api_key

from openai import OpenAI, APIConnectionError, APIStatusError, AuthenticationError


def main():
    if not get_api_key():
        print("Add OPENAI_API_KEY to the project .env file first.")
        return

    try:
        with OpenAI(api_key=get_api_key(), max_retries=0, timeout=30.0) as client:
            response = client.responses.create(
                model="gpt-6-astra",
                input="Reply with exactly: API connection successful.",
                max_output_tokens=100,
                store=False,
            )
        print(response.output_text or "The API replied without text. Tell me this result.")
    except AuthenticationError:
        print("Authentication failed. Check your API key locally; do not share it.")
    except APIConnectionError:
        print("Could not connect to OpenAI. Check your internet connection and retry.")
    except APIStatusError as error:
        # Show diagnostic codes only, never credentials or raw request details.
        print(f"API request failed: HTTP {error.status_code}; code: {error.code}.")


if __name__ == "__main__":
    main()
