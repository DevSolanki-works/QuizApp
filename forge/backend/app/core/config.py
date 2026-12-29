"""
config.py — Centralised settings loaded from environment variables.

WHY PYDANTIC SETTINGS:
  Pydantic's BaseSettings reads values from environment variables automatically.
  This means the same code works locally (via .env file) and on Cloud Run
  (via --set-env-vars flag) with zero code changes.
"""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """
    All configurable values for the Forge backend.
    Add new env vars here — never hardcode secrets in source files.
    """

    # Claude API key. Without one, custom topics get a few fixed questions.
    ANTHROPIC_API_KEY: str = ""

    # Chosen for its price, and because Anthropic allows apps used by
    # teenagers. Ask the owner before moving to another model.
    ANTHROPIC_MODEL: str = "claude-haiku-5-5"

    # Wikipedia slows down programs that don't say whose they are.
    WIKIPEDIA_USER_AGENT: str = "ForgeTrivia/1.0 (https://forgetrivia.online)"

    # Milestone 17: Google Auth
    GOOGLE_CLIENT_ID: str = ""

    # Supabase Auth JWT verification (July 2026 — replaces the
    # short-lived-Google-ID-token model entirely). Legacy HS256 shared
    # secret from Supabase Dashboard → Settings → API → JWT Settings.
    SUPABASE_JWT_SECRET: str = ""

    # Supabase REST access for push-token storage. This is the
    # SAME public anon key already embedded client-side in
    # frontend/app/supabase-client.js — safe to default here since it's
    # gated by Row Level Security, not secrecy.
    SUPABASE_URL: str = "https://ffstsbwkianjcjpqvmtv.supabase.co"
    SUPABASE_ANON_KEY: str = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImZmc3RzYndraWFuamNqcHF2bXR2Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODA1NTczMzYsImV4cCI6MjA5NjEzMzMzNn0.G04L8E8TD_C8GWyEBXf5eBWjvcIXXlF8WtlEVkmBhwo"

    # Supabase secret key (sb_secret_... or the legacy service_role key). It
    # bypasses Row Level Security, so it lives only on the server: never put it
    # in frontend code or commit it. Needed for push_tokens once
    # supabase/02_server_only_tables.sql has closed it to the public key.
    SUPABASE_SECRET_KEY: str = ""

    # Reject game sockets that claim an account without a play ticket. Turn on
    # only once most players have an app version that sends one.
    WS_REQUIRE_TICKET: bool = False

    # Push notifications (Firebase Cloud Messaging): the full Firebase service
    # account JSON, injected as a single env var from the
    # FIREBASE_SERVICE_ACCOUNT_JSON GitHub secret at deploy time. Never
    # committed — empty string locally means push is silently disabled
    # (see main.py), not a startup failure.
    FIREBASE_SERVICE_ACCOUNT_JSON: str = ""

    # Keep balances in the Supabase table player_wallets (needs
    # SUPABASE_SECRET_KEY and supabase/04_wallets.sql). Off means the JSON file
    # below, which Cloud Run wipes with every new instance: local runs only.
    WALLETS_IN_DATABASE: bool = False
    PROFILE_STORE_PATH: str = "app/data/profiles.json"

    # Save AI-written questions and reuse them (needs SUPABASE_SECRET_KEY and
    # supabase/07_question_bank.sql). Off means AI writes every custom quiz.
    QUESTION_BANK: bool = False

    # The daily challenge (needs supabase/08_daily_challenge.sql when
    # WALLETS_IN_DATABASE is on). Off means apps hide it.
    DAILY_CHALLENGE: bool = False

    # Friends and their daily challenge board (needs WALLETS_IN_DATABASE and
    # supabase/10_friends.sql). Off means apps hide it.
    FRIENDS: bool = False

    # Duels against a real player's earlier game when nobody is waiting (needs
    # supabase/12_saved_duels.sql when WALLETS_IN_DATABASE is on).
    SAVED_DUELS: bool = False

    @property
    def supabase_server_key(self) -> str:
        """Key for server-only tables; the public key until the secret one is set."""
        return self.SUPABASE_SECRET_KEY or self.SUPABASE_ANON_KEY

    class Config:
        # Load from a .env file when present (local dev).
        # In production (Cloud Run), real env vars take precedence automatically.
        env_file = ".env"
        env_file_encoding = "utf-8"


# Single shared instance — import this everywhere instead of re-instantiating.
settings = Settings()
