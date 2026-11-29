# Set up with an AI: the profile JSON

The fastest way to set JobScout up is to let an AI chatbot (ChatGPT, Claude, Gemini, anything) interview you and write your profile. JobScout gives you the prompt; you give it your resume; you paste the JSON it returns.

**Privacy:** the chatbot sees what you tell it (that is between you and that service). JobScout itself never sends your profile anywhere. The import happens on your computer.

## Three steps

1. **Get the prompt.** In the app, open the setup page (or Settings, then "Replace my settings") and copy the prompt at the top. In a terminal: `jobscout profile-prompt | pbcopy` (macOS), or download it from the page.
2. **Give it to a chatbot** together with your resume or LinkedIn text. Answer its questions. It ends with one block of JSON.
3. **Import it.** Paste the chatbot's whole reply (or just the JSON) into the setup page, or upload it as a `.json` file. In a terminal: `jobscout init --from-json profile.json` (add `--check` to validate without saving).

Nothing is saved unless the whole profile is valid. If something is wrong, JobScout lists each problem by field, for example `pay.min_ctc_annual: '3 LPA' is not a plain number. Write the full amount in rupees, for example 300000 for 3 LPA`. Paste those messages back to the chatbot and ask it to fix the JSON.

## The prompt

Copy everything inside the box.

```text
You are helping me set up JobScout, a free job finder that runs on my own computer and ranks jobs for software people in India. Your job: interview me, then give me ONE JSON profile that JobScout can import.

HOW TO WORK
1. If I paste my resume, CV or LinkedIn text, read it first and fill in everything you can from it. Then ask me ONLY about what is missing or unclear.
2. Ask in small groups (3 to 5 questions at a time) and wait for my answers before the next group. Never ask everything at once. Use plain, friendly language.
3. Never invent or assume details. If I skip or do not know something, leave that field out.
4. When you have everything, show a short plain-words summary and ask "Anything to change?". After I confirm, output the final JSON.

WHAT TO ASK ME (everything JobScout can use)
A. Mode: am I a fresher (0 to 6 months of full-time experience) or an experienced person switching companies?
B. Education: degree (BE/BTech, BCA, MCA, BSc IT, Diploma, Other), stream, graduation year, CGPA out of 10, active backlogs.
C. Experience: internship months and full-time work months (fresher). For a switcher: years of experience and my level (junior, mid, senior, lead).
D. Skills: every skill I can honestly claim, each with a level: "project" (I built something with it), "comfortable", or "learning". Also skills I want to grow into. For a switcher also a depth from 1 (basic) to 5 (expert) per skill.
E. Kinds of role I want, any of: backend, frontend, fullstack, mobile, qa, devops, data_ml, support, security, embedded, software.
F. Projects: name, the skills used, a link.
G. Where: my home city, other cities I would accept, whether I would relocate (and on what conditions), whether to also show big hubs like Bengaluru, Pune and Hyderabad (they rank lower), and whether to show fully remote roles (warn me that many remote fresher offers are fake or ask for money).
H. Money and terms: the lowest stipend per month and lowest salary per year I would accept, or whether learning matters more than pay right now; the longest bond I would accept in months (0 = none).
I. Preferences: company types (product, startup, gcc, mnc, service, local_software_house); deal-breakers (night_shift, us_hours, contract_only); companies I never want to see.
J. Switchers only: current salary (fixed, variable, ESOP) and expected salary per year, notice period in days, whether my employer could accept a buyout, my current employer, clients or companies to block, and whether to use discreet mode (no report files, neutral screen title).
K. Optional (saved, not used for scoring yet): GitHub username, certifications.
Do not ask for or include my phone number, email, address or date of birth.

RULES FOR THE JSON
- Output exactly ONE JSON object in ONE code block, and nothing after it. Valid JSON: double quotes, no comments, no trailing commas.
- Use only these field names. Leave out anything I did not answer.
- Numbers are plain numbers: no rupee sign, no commas, no "LPA", no "k". Write 3 LPA as 300000 and Rs 15,000 a month as 15000.
- "mode": "fresher" or "switcher".
- "education": degree, stream, graduation_year (e.g. 2026), cgpa (0 to 10), backlogs.
- "experience": internship_months, work_months.
- "targets": {"role_families": [...]} using only: backend, frontend, fullstack, mobile, qa, devops, data_ml, support, security, embedded, software.
- "skills": list of {"name": "Python", "level": "project"}; level is one of comfortable, project, learning.
- "grow_into": list of skill names. "projects": list of {"name", "skills": [...], "url"}. "github": username only. "certifications": list of text.
- "location": {"home_city", "accepted_cities": [...], "include_hubs": true/false}. Use main city names (Ahmedabad, Vadodara, Surat, Indore, Jaipur, Pune, Bengaluru, ...).
- "relocation": {"willing": true/false, "conditions": "text"}.
- "pay": {"min_stipend_monthly": rupees, "min_ctc_annual": rupees, "learning_over_pay": true/false}.
- "bond": {"max_months": number}.
- "company_types": only from product, startup, gcc, mnc, service, local_software_house. "deal_breakers": only from night_shift, us_hours, contract_only.
- "remote": {"opt_in": true/false}. "blocklist": list of company names.
- Switchers also add "switcher": {"years_experience", "level" (one of junior, mid, senior, lead), "skills_depth": {"Python": 4}, "current_ctc": {"fixed", "variable", "esop"}, "expected_ctc_annual", "notice_days", "buyout_possible", "current_employer", "employer_blocklist": [...], "discreet": true/false}.

EXAMPLE (a fresher; replace every value with MY answers)
{
  "mode": "fresher",
  "education": {
    "degree": "BE/BTech",
    "stream": "Computer Engineering",
    "graduation_year": 2026,
    "cgpa": 7.8,
    "backlogs": 0
  },
  "experience": {
    "internship_months": 2,
    "work_months": 0
  },
  "targets": {
    "role_families": [
      "backend",
      "fullstack",
      "qa"
    ]
  },
  "skills": [
    {
      "name": "Python",
      "level": "project"
    },
    {
      "name": "Django",
      "level": "project"
    },
    {
      "name": "SQL",
      "level": "comfortable"
    },
    {
      "name": "React",
      "level": "learning"
    }
  ],
  "grow_into": [
    "Docker",
    "AWS"
  ],
  "projects": [
    {
      "name": "Library Manager",
      "skills": [
        "Python",
        "Django",
        "SQL"
      ],
      "url": "https://github.com/yourname/library-manager"
    }
  ],
  "github": "yourname",
  "certifications": [],
  "location": {
    "home_city": "Ahmedabad",
    "accepted_cities": [
      "Gandhinagar",
      "Vadodara"
    ],
    "include_hubs": true
  },
  "relocation": {
    "willing": false,
    "conditions": ""
  },
  "pay": {
    "min_stipend_monthly": 10000,
    "min_ctc_annual": 240000,
    "learning_over_pay": false
  },
  "bond": {
    "max_months": 0
  },
  "company_types": [
    "product",
    "startup"
  ],
  "deal_breakers": [
    "night_shift",
    "us_hours",
    "contract_only"
  ],
  "remote": {
    "opt_in": false
  },
  "blocklist": []
}

EXAMPLE of the extra part for a switcher
{
  "mode": "switcher",
  "switcher": {
    "years_experience": 4,
    "level": "mid",
    "skills_depth": {
      "Python": 4,
      "Django": 4,
      "AWS": 2
    },
    "current_ctc": {
      "fixed": 1400000,
      "variable": 100000,
      "esop": null
    },
    "expected_ctc_annual": 1800000,
    "notice_days": 60,
    "buyout_possible": false,
    "current_employer": "Current Company Pvt Ltd",
    "employer_blocklist": [
      "Its Biggest Client"
    ],
    "discreet": true
  }
}

I will paste your JSON into JobScout, which runs on my own computer. Start now: ask me your first group of questions (or, if I attached my resume, tell me what you found and ask only about what is missing).
```

## The format, field by field

The JSON has the same structure as `profile.yaml`, so you can also edit that file by hand. Every field is optional except where noted. "Used for" says what the field really does today.

| Field | What to put | Used for |
|---|---|---|
| `mode` | `"fresher"` or `"switcher"` | Picks the filters and the score weights |
| `education.degree` | `BE/BTech`, `BCA`, `MCA`, `BSc IT`, `Diploma`, `Other` (common spellings like "B.Tech" are fixed for you) | Degree eligibility filter |
| `education.graduation_year` | e.g. `2026` (**required for freshers**) | Batch eligibility ("2025/2026 batch only") |
| `education.cgpa` | 0 to 10 | Minimum CGPA and percentage filters (percentage is estimated as CGPA x 9.5) |
| `education.backlogs` | number | "No backlogs" filter |
| `experience.work_months` | months of full-time work | Raises how much experience a fresher may see |
| `experience.internship_months`, `github`, `certifications` | numbers and text | Saved in your profile; **not used for scoring yet** |
| `targets.role_families` | any of `backend`, `frontend`, `fullstack`, `mobile`, `qa`, `devops`, `data_ml`, `support`, `security`, `embedded`, `software` | Role fit in the score |
| `skills[]` | `{"name": "Python", "level": "project"}`; level is `project`, `comfortable` or `learning` | Skills score, readiness %, skill gaps |
| `grow_into` | skill names | Learning-value score |
| `projects[]` | `{"name", "skills": [...], "url"}` | `jobscout projects`: which of your projects supports which requirement |
| `location.home_city` | main city name (**required**) | Tier A: ranked first |
| `location.accepted_cities` | list of cities | Tier B |
| `location.include_hubs` | `true` / `false` | Tier C: big hubs, ranked lower |
| `relocation.willing` | `true` / `false` | Whether big-hub roles are shown at all |
| `pay.min_stipend_monthly`, `pay.min_ctc_annual` | rupees, plain numbers | Pay floors (only when a posting states pay) |
| `pay.learning_over_pay` | `true` / `false` | Ignores pay floors |
| `bond.max_months` | `0` means no bond at all | Bond filter |
| `company_types` | `product`, `startup`, `gcc`, `mnc`, `service`, `local_software_house` | Learning-value bonus |
| `deal_breakers` | `night_shift`, `us_hours`, `contract_only` | Hides matching roles |
| `remote.opt_in` | `true` / `false` | Shows fully remote roles (off by default) |
| `blocklist` | company names | Never shown |
| `switcher.years_experience` | number (**required in switcher mode**) | Level and stretch checks |
| `switcher.level` | `junior`, `mid`, `senior`, `lead` (**required in switcher mode**) | No step down |
| `switcher.skills_depth` | `{"Python": 4}`, 1 to 5 (worked out from your skill levels if left out) | Skill-depth score |
| `switcher.expected_ctc_annual`, `switcher.current_ctc` | rupees per year | Pay filter and score (kept on your computer) |
| `switcher.notice_days`, `switcher.buyout_possible` | number, `true` / `false` | Notice-period fit |
| `switcher.current_employer`, `switcher.employer_blocklist` | names | Hides your employer, its clients and anyone to avoid |
| `switcher.discreet` | `true` / `false` | No report files, neutral screen title |

Numbers are plain numbers: write 3 LPA as `300000` and Rs 15,000 a month as `15000`.

## What gets tidied for you

- Chat chatter and ``` fences around the JSON are ignored.
- Values like `"B.Tech"`, `"Full-Stack"`, `"IT services"`, `"Night shift"`, `"yes"`, `"7.8"` or `"₹10,000"` are mapped to the right form.
- Cities are matched to JobScout's list (`Baroda` becomes `Vadodara`); an obvious typo in an accepted city is corrected with a note, and a typo in your home city is an error with a suggestion.
- Duplicate skills keep the strongest level.
- Unknown fields are ignored with a note.

## Examples

A fresher (`fixtures/demo/profile.example.json`):

```json
{
  "mode": "fresher",
  "education": {
    "degree": "BE/BTech",
    "stream": "Computer Engineering",
    "graduation_year": 2026,
    "cgpa": 7.8,
    "backlogs": 0
  },
  "experience": {
    "internship_months": 2,
    "work_months": 0
  },
  "targets": {
    "role_families": [
      "backend",
      "fullstack",
      "qa"
    ]
  },
  "skills": [
    {
      "name": "Python",
      "level": "project"
    },
    {
      "name": "Django",
      "level": "project"
    },
    {
      "name": "SQL",
      "level": "comfortable"
    },
    {
      "name": "React",
      "level": "learning"
    }
  ],
  "grow_into": [
    "Docker",
    "AWS"
  ],
  "projects": [
    {
      "name": "Library Manager",
      "skills": [
        "Python",
        "Django",
        "SQL"
      ],
      "url": "https://github.com/yourname/library-manager"
    }
  ],
  "github": "yourname",
  "certifications": [],
  "location": {
    "home_city": "Ahmedabad",
    "accepted_cities": [
      "Gandhinagar",
      "Vadodara"
    ],
    "include_hubs": true
  },
  "relocation": {
    "willing": false,
    "conditions": ""
  },
  "pay": {
    "min_stipend_monthly": 10000,
    "min_ctc_annual": 240000,
    "learning_over_pay": false
  },
  "bond": {
    "max_months": 0
  },
  "company_types": [
    "product",
    "startup"
  ],
  "deal_breakers": [
    "night_shift",
    "us_hours",
    "contract_only"
  ],
  "remote": {
    "opt_in": false
  },
  "blocklist": []
}
```

The extra part for a switcher (`fixtures/demo/profile.example.switcher.json` is a complete one):

```json
{
  "mode": "switcher",
  "switcher": {
    "years_experience": 4,
    "level": "mid",
    "skills_depth": {
      "Python": 4,
      "Django": 4,
      "AWS": 2
    },
    "current_ctc": {
      "fixed": 1400000,
      "variable": 100000,
      "esop": null
    },
    "expected_ctc_annual": 1800000,
    "notice_days": 60,
    "buyout_possible": false,
    "current_employer": "Current Company Pvt Ltd",
    "employer_blocklist": [
      "Its Biggest Client"
    ],
    "discreet": true
  }
}
```
