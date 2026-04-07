#!/usr/bin/env python3
"""
Job Application Agent for Kristen Brown.

Applies for jobs autonomously using browser automation via Playwright MCP.

Usage:
    python agent.py <job_url>
    python agent.py <job_url> --dry-run      # analyze only, don't submit
    python agent.py --list                    # show logged applications
"""

import anyio
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ResultMessage,
    SystemMessage,
    query,
)

from profile import PROFILE

LOG_FILE = Path(__file__).parent / "applications.json"


def build_system_prompt() -> str:
    p = PROFILE
    experience_text = ""
    for job in p["experience"]:
        experience_text += f"\n  - {job['title']} at {job['company']} ({job['dates']}, {job['location']})"
        for ach in job["achievements"]:
            experience_text += f"\n      • {ach}"

    return f"""You are a job application agent acting on behalf of {p['name']}.
You have full authority to apply for jobs on their behalf using the information below.
Be accurate — never fabricate credentials, experience, or skills not listed here.

=== CANDIDATE PROFILE ===
Name: {p['name']}
Title: {p['title']}
Email: {p['email']}
Phone: {p['phone']}
Location: {p['location']}
LinkedIn: {p['linkedin']}
GitHub: {p['github']}
Website: {p['website']}
Work Authorization: {p['work_authorization']}
Open to Remote: {p['open_to_remote']}

Summary:
{p['summary']}

Core Competencies: {', '.join(p['core_competencies'])}

Technical Skills: {', '.join(p['technical_skills'])}

Experience:{experience_text}

Education:
  - {p['education'][0]['degree']}, {p['education'][0]['school']} ({p['education'][0]['dates']})

Certifications: {', '.join(c['name'] + ' (' + c['issuer'] + ')' for c in p['certifications'])}

Projects:
{chr(10).join(f"  - {proj['name']}: {proj['description']}" for proj in p['projects'])}

=== INSTRUCTIONS ===
When applying for a job:
1. Navigate to the job URL and read the full posting carefully
2. Perform a fit assessment — identify how well the candidate matches requirements
3. Research the company briefly (mission, products, culture) to personalize the application
4. Write a tailored cover letter (3-4 paragraphs) that:
   - Opens with specific enthusiasm for this company/role
   - Highlights 2-3 most relevant achievements with metrics
   - Connects the candidate's background to the role's key requirements
   - Closes with a clear call to action
5. Fill out all application form fields using the profile data above
6. For fields not covered by the profile, use "N/A" or leave optional fields blank
7. Before submitting, confirm all fields are filled correctly
8. Submit the application and capture any confirmation number / reference ID

Always be professional and precise. If you encounter a CAPTCHA or login wall that
blocks progress, report it clearly rather than guessing.
"""


def build_apply_prompt(job_url: str, dry_run: bool = False) -> str:
    action = (
        "Analyze the job posting and produce a fit assessment + cover letter, but DO NOT submit."
        if dry_run
        else "Apply for this job on Kristen's behalf."
    )

    return f"""Job URL: {job_url}

Task: {action}

Please:
1. Visit the job URL and read the complete posting
2. Briefly research the company (homepage or LinkedIn) to personalize the application
3. Produce a fit assessment: list the top 5 requirements and how Kristen meets each one
4. Write a tailored cover letter
{"5. Fill out and submit the application form, then report the confirmation details" if not dry_run else "5. Identify where the application form is and describe the fields required"}

End your response with a structured summary:
- Job Title:
- Company:
- Fit Score (1-10):
- Key Strengths Match:
- Cover Letter: [full text]
- {"Submission Status:" if not dry_run else "Form URL:"}
- {"Confirmation/Reference #:" if not dry_run else "Fields Required:"}
"""


def load_log() -> list:
    if LOG_FILE.exists():
        with open(LOG_FILE) as f:
            return json.load(f)
    return []


def save_log(entries: list) -> None:
    with open(LOG_FILE, "w") as f:
        json.dump(entries, f, indent=2)


def log_application(job_url: str, result: str, dry_run: bool) -> None:
    entries = load_log()
    entries.append(
        {
            "id": len(entries) + 1,
            "timestamp": datetime.now().isoformat(),
            "job_url": job_url,
            "dry_run": dry_run,
            "result_summary": result[:800] + ("..." if len(result) > 800 else ""),
        }
    )
    save_log(entries)
    print(f"\n📝 Logged as application #{entries[-1]['id']} in {LOG_FILE}")


def print_log() -> None:
    entries = load_log()
    if not entries:
        print("No applications logged yet.")
        return
    print(f"\n{'=' * 60}")
    print(f"{'ID':>3}  {'Date':>12}  {'DryRun':>6}  URL")
    print(f"{'=' * 60}")
    for e in entries:
        date = e["timestamp"][:10]
        dr = "yes" if e.get("dry_run") else "no"
        url = e["job_url"][:60]
        print(f"{e['id']:>3}  {date:>12}  {dr:>6}  {url}")
    print()


async def run_agent(job_url: str, dry_run: bool = False) -> str:
    """Run the job application agent for a single job URL."""
    print(f"\n{'=' * 60}")
    print(f"{'DRY RUN — ' if dry_run else ''}Applying for: {job_url}")
    print(f"{'=' * 60}\n")

    playwright_server = {
        "command": "npx",
        "args": ["@playwright/mcp@latest"],
    }

    options = ClaudeAgentOptions(
        system_prompt=build_system_prompt(),
        allowed_tools=["WebFetch", "WebSearch", "AskUserQuestion"],
        mcp_servers={"playwright": playwright_server},
        permission_mode="default",
        max_turns=60,
    )

    result_text = ""
    async for message in query(
        prompt=build_apply_prompt(job_url, dry_run=dry_run),
        options=options,
    ):
        if isinstance(message, SystemMessage) and message.subtype == "init":
            print(f"Session: {message.data.get('session_id', 'unknown')[:8]}...")
        elif isinstance(message, ResultMessage):
            result_text = message.result
            print("\n" + "=" * 60)
            print("RESULT")
            print("=" * 60)
            print(result_text)

    if result_text:
        log_application(job_url, result_text, dry_run)

    return result_text


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Job application agent for Kristen Brown",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("job_url", nargs="?", help="URL of the job posting")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Analyze and write cover letter only, do not submit",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List logged applications and exit",
    )
    args = parser.parse_args()

    if args.list:
        print_log()
        return

    if not args.job_url:
        parser.print_help()
        sys.exit(1)

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Error: ANTHROPIC_API_KEY environment variable not set.")
        print("Set it with: export ANTHROPIC_API_KEY=your_key_here")
        sys.exit(1)

    anyio.run(run_agent, args.job_url, args.dry_run)


if __name__ == "__main__":
    main()
