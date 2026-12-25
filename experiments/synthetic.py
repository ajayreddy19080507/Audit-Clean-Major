"""Seeded synthetic tables with known ground truth (dirty + clean) for controlled experiments."""
from __future__ import annotations

import random

from auditclean_core import Frame

COLS = ["Name", "City", "State", "Phone", "Joined", "Score", "Email", "Dept"]
FIRST = ["Maria", "James", "Priya", "Omar", "Chloe", "Daniel", "Ana", "Ethan", "Sofia", "Liam", "Noor", "Grace",
         "Hugo", "Isabel", "Tom", "Leila", "Ravi", "Emma", "Marcus", "Nina", "Kofi", "Zoe", "Ben", "Hana", "Arjun",
         "Meena", "Karthik", "Divya", "Sana", "Vikram"]
LAST = ["Sharma", "Reddy", "Walker", "McDonald", "O'Connor", "DeLuca", "Alvarez", "Gonzalez", "Salazar", "Nair",
        "Patel", "Rao", "Iyer", "Brooks", "Turner", "Carter", "Mensah", "McKenzie", "Smith-Jones", "Chen", "Silva",
        "Baker", "Hassan", "Farouk", "Sato", "Ahmed", "Kim", "Rossi", "Lopez", "Martin"]
CITIES = [("Birmingham", "AL"), ("Dothan", "AL"), ("Mobile", "AL"), ("Montgomery", "AL"), ("Tuscaloosa", "AL"),
          ("Huntsville", "AL"), ("Alexander City", "AL"), ("Gadsden", "AL"), ("Atlanta", "GA"), ("Savannah", "GA"),
          ("Macon", "GA"), ("Valdosta", "GA"), ("Gainesville", "GA"), ("Albany", "GA"), ("Augusta", "GA"),
          ("Calhoun", "GA"), ("LaGrange", "GA"), ("McDonough", "GA"), ("Miami", "FL"), ("Tampa", "FL"),
          ("Orlando", "FL"), ("Pensacola", "FL"), ("Palm Beach", "FL"), ("Daytona Beach", "FL"),
          ("Fort Lauderdale", "FL"), ("Jacksonville", "FL"), ("St. Petersburg", "FL"), ("DeLand", "FL"),
          ("Winter Park", "FL"), ("Panama City", "FL"), ("Winston-Salem", "NC"), ("Chapel Hill", "NC")]
DEPTS = {"Computer Science": ["CSE", "Comp Sci", "Computer Sci."], "Electronics": ["ECE", "Elec. & Comm."],
         "Mechanical": ["MECH", "Mech Engg"], "Civil": ["CIVIL", "Civil Engg"], "Chemical": ["CHEM", "Chem Engg"],
         "Electrical": ["EEE", "Elec. Engg"], "Information Technology": ["IT", "Info Tech"],
         "Biotechnology": ["BT", "Biotech"]}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def make_table(seed: int, n_rows: int = 250) -> tuple[Frame, Frame]:
    rng = random.Random(seed)
    clean, dirty = [], []
    for _ in range(n_rows):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        city, state = rng.choice(CITIES)
        digits = str(rng.randint(6, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(9))
        d, m, y = rng.randint(1, 28), rng.randint(1, 12), rng.randint(2016, 2024)
        score = "N/A" if rng.random() < 0.12 else str(rng.randint(35, 100))
        email = f"{first.lower()}.{''.join(ch for ch in last.lower() if ch.isalnum())}@college.edu"
        dept = rng.choice(list(DEPTS))
        row = [f"{first} {last}", city, state, digits, f"{d:02d}-{m:02d}-{y}", score, email, dept]
        clean.append(row)
        x = list(row)
        if rng.random() < 0.05:
            x[0] = rng.choice([" ", ""]) + x[0] + rng.choice(["", " "]) + " "
        if rng.random() < 0.06:
            x[1] = rng.choice([" " + city, city + " ", " " + city + " "])
        if rng.random() < 0.08:
            x[2] = state.lower()
        if rng.random() < 0.35:
            x[3] = rng.choice([f"+91 {digits[:5]}-{digits[5:]}", f"{digits[:5]} {digits[5:]}",
                               f"({digits[:3]}) {digits[3:6]} {digits[6:]}", f"+91{digits}"])
        if rng.random() < 0.40:
            x[4] = rng.choice([f"{y}-{m:02d}-{d:02d}", f"{d}/{m}/{y}", f"{MONTHS[m - 1]} {d}, {y}"])
        if rng.random() < 0.08:
            x[6] = email.upper()
        if rng.random() < 0.35:
            x[7] = rng.choice(DEPTS[dept])
        dirty.append(x)
    return Frame.from_rows(COLS, dirty), Frame.from_rows(COLS, clean)
