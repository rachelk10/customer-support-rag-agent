"""Dummy settings for the tests.

pytest loads this file before the test modules. load_dotenv() does not override
variables that are already set, so a real key in .env is never used by the tests.
"""

import os

os.environ["OPENAI_API_KEY"] = "test-key"
os.environ["GOOGLE_CLIENT_ID"] = "test-client-id"
os.environ["STAFF_EMAILS"] = "staff@example.com"
