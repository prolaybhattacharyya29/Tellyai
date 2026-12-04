"""
scripts/trigger_call.py

Fires an outbound Retell AI call for a specific campaign + customer.

Architecture (matches the deployed backend):
    1. Push agent_banking_system.md VERBATIM to the Retell LLM as general_prompt.
       Placeholders like {{opening_line}}, {{campaign_rules}}, {{customer_profile}},
       {{response_language}} are kept INTACT so Retell can substitute them per-call.
    2. Fire the call with dynamic variables. Retell interpolates them into
       the template at call time.

This way local and web-UI calls behave identically.

Usage:
    python -m scripts.trigger_call --campaign cross_sell --customer_id XS-10000
    python -m scripts.trigger_call --campaign cross_sell --customer_id XS-10000 --language hi-en
"""

import argparse
import os
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from retell import Retell

PROJECT_ROOT = Path(__file__).parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DATA_DIR = Path(os.getenv(
    "CAMPAIGN_DATA_DIR",
    r"C:\Users\Prolay Bhattacharyya\OneDrive\Documents\Toki data"
))

RETELL_API_KEY = os.getenv("RETELL_API_KEY")
RETELL_AGENT_ID = os.getenv("RETELL_AGENT_ID")
RETELL_LLM_ID = os.getenv("RETELL_LLM_ID")
RETELL_FROM_NUMBER = os.getenv("RETELL_FROM_NUMBER")

CAMPAIGNS = [
    "cross_sell", "pre_approved", "reactivation", "winback",
    "payment_reminder", "early_collections", "onboarding",
    "emi_conversion", "renewal", "pre_closure",
    "lead_followup", "nps_feedback",
]

CAMPAIGN_INTROS = {
    "cross_sell":         "I'm calling with a product opportunity that might suit your profile.",
    "pre_approved":       "I'm calling because you have a pre-approved loan offer ready and waiting for you.",
    "reactivation":       "It's been a while since we've connected, and I'm calling with a special offer for returning customers like yourself.",
    "winback":            "I'm calling to reconnect and share something we've put together specially for you.",
    "payment_reminder":   "I'm calling with a friendly reminder about your upcoming EMI payment.",
    "early_collections":  "I'm calling about your loan account and would like to work with you on bringing it current.",
    "onboarding":         "I'm calling to welcome you to Toki and help you make the most of your new product.",
    "emi_conversion":     "I'm calling because there's an option to convert your outstanding card balance into a more manageable EMI plan.",
    "renewal":            "I'm calling about an upcoming renewal on one of your products with us.",
    "pre_closure":        "I'm calling because your loan with us is nearing its final payments, and I wanted to discuss the options available.",
    "lead_followup":      "I'm following up on your recent interest in one of our products.",
    "nps_feedback":       "I'm calling to get your quick feedback on your recent experience with Toki.",
}


# UI language value -> language name used in the prompt's {{response_language}}
# Accepts both language codes (en-US, vi-VN) and display names (English, Vietnamese)
LANGUAGE_NAMES = {
    # Codes
    "en-US": "English",
    "en-IN": "English",
    "vi-VN": "Vietnamese",
    "hi-IN": "Hindi",
    "bn-IN": "Bengali",
    "hi-en": "Hinglish (natural Hindi-English code-switching as spoken in urban India)",
    # Display names
    "English": "English",
    "Hindi": "Hindi",
    "Vietnamese": "Vietnamese",
    "Bengali": "Bengali",
    "Hinglish": "Hinglish (natural Hindi-English code-switching as spoken in urban India)",
}


def resolve_response_language(language_code):
    """Map UI language (code or display name) to the language name for the LLM prompt."""
    if not language_code:
        return "English"
    if language_code in LANGUAGE_NAMES:
        return LANGUAGE_NAMES[language_code]
    language_lower = str(language_code).lower()
    for key, name in LANGUAGE_NAMES.items():
        if key.lower() == language_lower:
            return name
    return "English"


def load_campaign_data(campaign):
    csv_path = DATA_DIR / f"{campaign}.csv"
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Campaign data not found: {csv_path}\n"
            f"Check the file exists in: {DATA_DIR}"
        )
    return pd.read_csv(csv_path, dtype=str)


def load_campaign_prompt(campaign):
    prompt_path = PROJECT_ROOT / "prompts" / "campaigns" / f"{campaign}.md"
    if not prompt_path.exists():
        raise FileNotFoundError(f"Campaign prompt not found: {prompt_path}")
    return prompt_path.read_text(encoding="utf-8")


def load_system_template():
    """Load agent_banking_system.md VERBATIM - keep {{placeholders}} intact.
    Campaign content, customer profile, and response language are passed as dynamic
    variables at call time; Retell substitutes the placeholders per-call."""
    prompt_path = PROJECT_ROOT / "prompts" / "agent_banking_system.md"
    if not prompt_path.exists():
        raise FileNotFoundError(f"Agent system prompt not found: {prompt_path}")
    return prompt_path.read_text(encoding="utf-8")


def extract_first_name(full_name):
    """For Vietnamese names like 'Nguyen Thi Minh Chi', the given name is the
    last word ('Chi'). Works adequately for other naming conventions too."""
    if not full_name or not full_name.strip():
        return "there"
    parts = full_name.strip().split()
    return parts[-1] if parts else "there"


def make_opening_line(campaign, first_name, language="en-US"):
    """Generate the opening line Marissa speaks first. MUST disclose AI identity.
    The opening is produced in the target language so Marissa opens in-language.
    """
    intro = CAMPAIGN_INTROS.get(
        campaign,
        "I'm calling from Toki with something I think might interest you."
    )

    lang = (language or "").lower()

    # Hinglish — natural to weave English banking terms with Hindi connectives
    if "hinglish" in lang or lang == "hi-en":
        return (
            f"Hi {first_name}, main Marissa bol rahi hoon, Toki ki taraf se ek AI assistant. "
            f"{intro} Kya aapke paas baat karne ke liye ek minute hai?"
        )

    # Pure Hindi
    if "hindi" in lang or (lang.startswith("hi") and lang != "hi-en"):
        return (
            f"Namaste {first_name}, main Marissa hoon, Toki ki taraf se bulaane waali "
            f"ek AI assistant. Kya aapke paas baat karne ke liye ek minute hai?"
        )

    # Bengali
    if "bengali" in lang or lang.startswith("bn"):
        return (
            f"Namaskar {first_name}, ami Marissa, Toki-r pokhkho theke phone korchhi "
            f"ekta AI assistant hisebe. Apnar ki ekta minute kotha bolar jonno ache?"
        )

    # Vietnamese
    if "vietnamese" in lang or lang.startswith("vi"):
        return (
            f"Xin chào {first_name}, tôi là Marissa, một trợ lý AI đang gọi thay mặt "
            f"cho Toki. Bạn có một phút để trò chuyện nhanh không?"
        )

    # Default: English
    return (
        f"Hi {first_name}, this is Marissa, an AI assistant calling on behalf of "
        f"Toki. {intro} Do you have a quick minute to chat?"
    )


def profile_to_text(row):
    """Format a customer row as a readable context block for Marissa."""
    lines = []
    for col, val in row.items():
        s = str(val).strip()
        if not s or s.lower() == "nan":
            continue
        pretty = col.replace("_", " ").title()
        lines.append(f"- {pretty}: {s}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Trigger a Retell AI outbound call")
    parser.add_argument("--campaign", required=True, choices=CAMPAIGNS)
    parser.add_argument("--customer_id", required=True)
    parser.add_argument("--language", default="en-US",
                        help="Language code or name (e.g. en-US, vi-VN, hi-IN, hi-en, bn-IN, "
                             "English, Vietnamese, Hindi, Hinglish, Bengali)")
    parser.add_argument("--skip-llm-update", action="store_true",
                        help="Skip re-pushing the LLM template (faster for rapid repeat tests)")
    args = parser.parse_args()

    missing = [k for k, v in {
        "RETELL_API_KEY": RETELL_API_KEY,
        "RETELL_AGENT_ID": RETELL_AGENT_ID,
        "RETELL_LLM_ID": RETELL_LLM_ID,
        "RETELL_FROM_NUMBER": RETELL_FROM_NUMBER,
    }.items() if not v]
    if missing:
        print(f"[ERROR] Missing env vars: {', '.join(missing)}")
        sys.exit(1)

    print(f"[INFO] Data folder: {DATA_DIR}")
    print(f"[INFO] Campaign:    {args.campaign}")
    print(f"[INFO] Customer:    {args.customer_id}")

    df = load_campaign_data(args.campaign)
    match = df[df["customer_id"] == args.customer_id]
    if len(match) == 0:
        print(f"[ERROR] No customer found with id {args.customer_id} in {args.campaign}.csv")
        sys.exit(1)
    row = match.iloc[0].to_dict()

    client = Retell(api_key=RETELL_API_KEY)

    # --- Step 1: push the CLEAN template to the LLM (placeholders intact) ---
    if not args.skip_llm_update:
        template = load_system_template()
        client.llm.update(llm_id=RETELL_LLM_ID, general_prompt=template)
        print(f"[OK] LLM template pushed ({len(template)} chars, placeholders intact)")

    # --- Step 2: build the per-call dynamic variables ---
    campaign_rules = load_campaign_prompt(args.campaign)
    customer_profile = profile_to_text(row)
    first_name = extract_first_name(row.get("name", ""))
    opening_line = make_opening_line(args.campaign, first_name, language=args.language)
    response_language = resolve_response_language(args.language)

    print(f"[INFO] First name:   {first_name}")
    print(f"[INFO] Phone:        {row.get('phone', '(missing)')}")
    print(f"[INFO] Language:     {args.language} -> {response_language}")

    # --- Step 3: fire the call ---
    resp = client.call.create_phone_call(
        from_number=RETELL_FROM_NUMBER,
        to_number=row["phone"],
        override_agent_id=RETELL_AGENT_ID,
        retell_llm_dynamic_variables={
            "opening_line": opening_line,
            "customer_profile": customer_profile,
            "campaign_rules": campaign_rules,
            "response_language": response_language,
        },
        metadata={
            "campaign": args.campaign,
            "customer_id": args.customer_id,
            "language": args.language,
            "response_language": response_language,
        },
    )
    print(f"[OK] Call fired: call_id={resp.call_id}")


if __name__ == "__main__":
    main()