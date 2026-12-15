"""Idempotent baseline data: syllabus, plans, achievements, bootstrap admin.

Only taxonomy, plans and clearly-labelled demo questions are seeded. No invented
"real" exam content is created; production content must arrive through imports
or admin authoring and pass review.
"""
from __future__ import annotations

import logging
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .models import (
    Achievement,
    Admin,
    Announcement,
    Chapter,
    ContentSource,
    Plan,
    Question,
    Subject,
    SystemSetting,
    Topic,
)
from .security import hash_password, verify_password

logger = logging.getLogger(__name__)

SYLLABUS = {
    "Physics": {
        "code": "PHY",
        "chapters": [
            ("Units and Measurements", ["SI units", "Dimensional analysis", "Errors"]),
            ("Kinematics", ["Motion in a straight line", "Projectile motion", "Relative velocity"]),
            ("Laws of Motion", ["Newton's laws", "Friction", "Circular motion"]),
            ("Work, Energy and Power", ["Work-energy theorem", "Conservation of energy", "Power"]),
            ("Rotational Motion", ["Moment of inertia", "Torque", "Angular momentum"]),
            ("Gravitation", ["Newton's law of gravitation", "Orbital motion", "Escape velocity"]),
            ("Thermodynamics", ["First law", "Second law", "Thermodynamic processes"]),
            ("Current Electricity", ["Ohm's law", "Kirchhoff's laws", "Wheatstone bridge"]),
            ("Magnetism", ["Magnetic force", "Biot-Savart law", "Electromagnetic induction"]),
            ("Optics", ["Ray optics", "Lenses and mirrors", "Wave optics"]),
            ("Modern Physics", ["Photoelectric effect", "Atomic models", "Nuclear physics"]),
        ],
    },
    "Chemistry": {
        "code": "CHE",
        "chapters": [
            ("Some Basic Concepts of Chemistry", ["Mole concept", "Stoichiometry", "Concentration terms"]),
            ("Atomic Structure", ["Quantum numbers", "Electronic configuration", "Bohr model"]),
            ("Chemical Bonding", ["VSEPR", "Hybridisation", "Molecular orbital theory"]),
            ("Thermodynamics", ["Enthalpy", "Entropy", "Gibbs free energy"]),
            ("Equilibrium", ["Chemical equilibrium", "Ionic equilibrium", "Buffer solutions"]),
            ("Redox Reactions", ["Oxidation numbers", "Balancing redox equations"]),
            ("Hydrocarbons", ["Alkanes", "Alkenes", "Aromatic compounds"]),
            ("Haloalkanes and Haloarenes", ["Nucleophilic substitution", "SN1 and SN2"]),
            ("Alcohols, Phenols and Ethers", ["Preparation", "Reactions", "Acidity"]),
            ("Biomolecules", ["Carbohydrates", "Proteins", "Nucleic acids"]),
        ],
    },
    "Botany": {
        "code": "BOT",
        "chapters": [
            ("Cell Structure and Function", ["Cell organelles", "Plasma membrane", "Cell cycle"]),
            ("Plant Kingdom", ["Algae", "Bryophytes", "Angiosperms"]),
            ("Morphology of Flowering Plants", ["Root", "Stem", "Leaf", "Flower"]),
            ("Photosynthesis", ["Light reaction", "Calvin cycle", "Photorespiration"]),
            ("Respiration in Plants", ["Glycolysis", "Krebs cycle", "Electron transport"]),
            ("Principles of Inheritance", ["Mendel's laws", "Linkage", "Pedigree analysis"]),
            ("Ecology", ["Ecosystems", "Biodiversity", "Population interactions"]),
        ],
    },
    "Zoology": {
        "code": "ZOO",
        "chapters": [
            ("Animal Kingdom", ["Classification", "Phyla characteristics"]),
            ("Human Physiology", ["Digestion", "Respiration", "Circulation"]),
            ("Human Reproduction", ["Male reproductive system", "Female reproductive system", "Gametogenesis"]),
            ("Reproductive Health", ["Contraception", "STDs", "Infertility"]),
            ("Evolution", ["Darwinism", "Evidence for evolution", "Human evolution"]),
            ("Biotechnology", ["Recombinant DNA", "PCR", "Applications"]),
        ],
    },
}

DEMO_QUESTIONS = [
    {
        "subject": "Physics", "chapter": "Kinematics", "difficulty": "easy",
        "stem": "A body moves 6 m north, then 8 m east. What is the magnitude of its displacement from the starting point?",
        "options": [{"key": "A", "text": "10 m"}, {"key": "B", "text": "14 m"},
                    {"key": "C", "text": "2 m"}, {"key": "D", "text": "48 m"}],
        "correct_keys": ["A"],
        "explanation": "The two displacements are perpendicular, so the resultant is sqrt(6^2 + 8^2) = 10 m.",
    },
    {
        "subject": "Physics", "chapter": "Current Electricity", "difficulty": "medium",
        "stem": "Two resistors of 3 ohm and 6 ohm are connected in parallel. What is the equivalent resistance?",
        "options": [{"key": "A", "text": "9 ohm"}, {"key": "B", "text": "2 ohm"},
                    {"key": "C", "text": "4.5 ohm"}, {"key": "D", "text": "0.5 ohm"}],
        "correct_keys": ["B"],
        "explanation": "For parallel resistors 1/R = 1/3 + 1/6 = 1/2, hence R = 2 ohm.",
    },
    {
        "subject": "Physics", "chapter": "Modern Physics", "difficulty": "medium",
        "stem": "In the photoelectric effect, increasing the intensity of incident light (frequency unchanged) mainly increases:",
        "options": [{"key": "A", "text": "the maximum kinetic energy of photoelectrons"},
                    {"key": "B", "text": "the number of photoelectrons emitted per second"},
                    {"key": "C", "text": "the threshold frequency"},
                    {"key": "D", "text": "the work function of the metal"}],
        "correct_keys": ["B"],
        "explanation": "Intensity sets the photon count per second, so the saturation photocurrent rises. Energy per photon depends only on frequency.",
    },
    {
        "subject": "Chemistry", "chapter": "Some Basic Concepts of Chemistry", "difficulty": "easy",
        "stem": "How many moles are present in 18 g of water? (Molar mass of water = 18 g/mol)",
        "options": [{"key": "A", "text": "0.5 mol"}, {"key": "B", "text": "1 mol"},
                    {"key": "C", "text": "2 mol"}, {"key": "D", "text": "18 mol"}],
        "correct_keys": ["B"],
        "explanation": "Moles = mass / molar mass = 18 / 18 = 1 mol.",
    },
    {
        "subject": "Chemistry", "chapter": "Atomic Structure", "difficulty": "medium",
        "stem": "The maximum number of electrons that can occupy the n = 2 shell is:",
        "options": [{"key": "A", "text": "2"}, {"key": "B", "text": "8"},
                    {"key": "C", "text": "18"}, {"key": "D", "text": "32"}],
        "correct_keys": ["B"],
        "explanation": "Capacity of a shell is 2n^2, so for n = 2 it is 2 x 4 = 8 electrons.",
    },
    {
        "subject": "Chemistry", "chapter": "Equilibrium", "difficulty": "hard",
        "stem": "For a weak acid with Ka = 1e-5, the pH of a 0.1 M solution is approximately:",
        "options": [{"key": "A", "text": "1"}, {"key": "B", "text": "3"},
                    {"key": "C", "text": "5"}, {"key": "D", "text": "7"}],
        "correct_keys": ["B"],
        "explanation": "[H+] = sqrt(Ka x C) = sqrt(1e-6) = 1e-3 M, so pH = 3.",
    },
    {
        "subject": "Botany", "chapter": "Photosynthesis", "difficulty": "medium",
        "stem": "In C4 plants, the primary CO2 acceptor is:",
        "options": [{"key": "A", "text": "Ribulose bisphosphate (RuBP)"},
                    {"key": "B", "text": "Phosphoenolpyruvate (PEP)"},
                    {"key": "C", "text": "3-phosphoglycerate (3-PGA)"},
                    {"key": "D", "text": "Oxaloacetate"}],
        "correct_keys": ["B"],
        "explanation": "In mesophyll cells of C4 plants, PEP carboxylase fixes CO2 onto PEP to form oxaloacetate.",
    },
    {
        "subject": "Botany", "chapter": "Cell Structure and Function", "difficulty": "easy",
        "stem": "Which organelle is described as the powerhouse of the cell?",
        "options": [{"key": "A", "text": "Ribosome"}, {"key": "B", "text": "Mitochondrion"},
                    {"key": "C", "text": "Golgi apparatus"}, {"key": "D", "text": "Lysosome"}],
        "correct_keys": ["B"],
        "explanation": "Mitochondria generate most cellular ATP through oxidative phosphorylation.",
    },
    {
        "subject": "Botany", "chapter": "Principles of Inheritance", "difficulty": "hard",
        "stem": "A cross between two heterozygous tall pea plants (Tt x Tt) produces offspring in which phenotypic ratio?",
        "options": [{"key": "A", "text": "1:1"}, {"key": "B", "text": "3:1"},
                    {"key": "C", "text": "1:2:1"}, {"key": "D", "text": "9:3:3:1"}],
        "correct_keys": ["B"],
        "explanation": "Tt x Tt gives 3 tall : 1 dwarf phenotypically (genotypic ratio 1:2:1).",
    },
    {
        "subject": "Zoology", "chapter": "Human Physiology", "difficulty": "easy",
        "stem": "Which blood vessel carries oxygenated blood from the lungs to the heart?",
        "options": [{"key": "A", "text": "Pulmonary artery"}, {"key": "B", "text": "Pulmonary vein"},
                    {"key": "C", "text": "Vena cava"}, {"key": "D", "text": "Aorta"}],
        "correct_keys": ["B"],
        "explanation": "The pulmonary vein is the only vein carrying oxygenated blood, returning it to the left atrium.",
    },
    {
        "subject": "Zoology", "chapter": "Human Reproduction", "difficulty": "medium",
        "stem": "Fertilisation in humans normally occurs in the:",
        "options": [{"key": "A", "text": "Uterus"}, {"key": "B", "text": "Ampulla of the fallopian tube"},
                    {"key": "C", "text": "Ovary"}, {"key": "D", "text": "Cervix"}],
        "correct_keys": ["B"],
        "explanation": "Fusion of sperm and ovum typically takes place in the ampullary-isthmic junction of the oviduct.",
    },
    {
        "subject": "Zoology", "chapter": "Biotechnology", "difficulty": "medium",
        "stem": "Which enzyme is used to join two DNA fragments during recombinant DNA construction?",
        "options": [{"key": "A", "text": "DNA ligase"}, {"key": "B", "text": "DNA polymerase"},
                    {"key": "C", "text": "Restriction endonuclease"}, {"key": "D", "text": "Reverse transcriptase"}],
        "correct_keys": ["A"],
        "explanation": "DNA ligase seals the phosphodiester backbone between compatible sticky ends.",
    },
]

PLANS = [
    {
        "code": "free", "name": "Free", "price_cents": 0, "duration_days": 30, "sort_order": 0,
        "benefits": ["Daily practice limit", "Selected tests", "Basic analytics"],
        "limits": {"daily_questions": 30, "test_access": ["free"], "analytics_level": "basic",
                   "revision_mode": False, "max_bookmarks": 25, "full_mock_tests": False},
    },
    {
        "code": "premium", "name": "Premium Monthly", "price_cents": 29900, "duration_days": 30,
        "sort_order": 1,
        "benefits": ["Unlimited practice", "Full test series", "Detailed analytics", "Revision mode"],
        "limits": {"daily_questions": -1, "test_access": ["free", "premium", "pro"],
                   "analytics_level": "full", "revision_mode": True, "max_bookmarks": 5000,
                   "full_mock_tests": True},
    },
    {
        "code": "quarterly", "name": "Premium Quarterly", "price_cents": 79900, "duration_days": 90,
        "sort_order": 2,
        "benefits": ["Unlimited practice", "Full test series", "Detailed analytics", "Priority support"],
        "limits": {"daily_questions": -1, "test_access": ["free", "premium", "pro"],
                   "analytics_level": "full", "revision_mode": True, "max_bookmarks": 5000,
                   "full_mock_tests": True},
    },
    {
        "code": "annual", "name": "Premium Annual", "price_cents": 249900, "duration_days": 365,
        "sort_order": 3,
        "benefits": ["Everything in quarterly", "Best value", "Early access to new tests"],
        "limits": {"daily_questions": -1, "test_access": ["free", "premium", "pro"],
                   "analytics_level": "full", "revision_mode": True, "max_bookmarks": 5000,
                   "full_mock_tests": True},
    },
]

ACHIEVEMENTS = [
    {"code": "first_practice", "title": "First Practice", "icon_key": "spark",
     "description": "Answer your first practice question.", "criteria": {"metric": "questions_answered", "value": 1}},
    {"code": "consistency_7", "title": "7-Day Consistency", "icon_key": "flame",
     "description": "Maintain a 7-day study streak.", "criteria": {"metric": "streak", "value": 7}},
    {"code": "chapter_explorer", "title": "Chapter Explorer", "icon_key": "compass",
     "description": "Practice questions from all four subjects.", "criteria": {"metric": "subjects_practiced", "value": 4}},
    {"code": "test_finisher", "title": "Test Finisher", "icon_key": "flag",
     "description": "Complete your first timed test.", "criteria": {"metric": "tests_completed", "value": 1}},
    {"code": "accuracy_75", "title": "Accuracy Milestone", "icon_key": "target",
     "description": "Reach 75% accuracy across at least 20 answered questions.",
     "criteria": {"metric": "accuracy", "value": 75, "min_attempts": 20}},
    {"code": "questions_100", "title": "Century", "icon_key": "medal",
     "description": "Answer 100 questions.", "criteria": {"metric": "questions_answered", "value": 100}},
]


def seed_all(db: Session) -> None:
    _seed_syllabus(db)
    _seed_plans(db)
    _seed_achievements(db)
    _seed_demo_content(db)
    _seed_admin(db)
    _seed_settings(db)
    db.commit()


def _seed_syllabus(db: Session) -> None:
    for order, (name, data) in enumerate(SYLLABUS.items()):
        subject = db.execute(select(Subject).where(Subject.name == name)).scalar_one_or_none()
        if not subject:
            subject = Subject(name=name, code=data["code"], order=order)
            db.add(subject)
            db.flush()
        for chapter_order, (chapter_name, topics) in enumerate(data["chapters"]):
            chapter = db.execute(
                select(Chapter).where(Chapter.subject_id == subject.id, Chapter.name == chapter_name)
            ).scalar_one_or_none()
            if not chapter:
                chapter = Chapter(subject_id=subject.id, name=chapter_name, order=chapter_order)
                db.add(chapter)
                db.flush()
            for topic_name in topics:
                exists = db.execute(
                    select(Topic).where(Topic.chapter_id == chapter.id, Topic.name == topic_name)
                ).scalar_one_or_none()
                if not exists:
                    db.add(Topic(chapter_id=chapter.id, name=topic_name))
    db.flush()


def _seed_plans(db: Session) -> None:
    for plan_data in PLANS:
        plan = db.execute(select(Plan).where(Plan.code == plan_data["code"])).scalar_one_or_none()
        if not plan:
            db.add(Plan(**plan_data, is_demo=True))
    db.flush()


def _seed_achievements(db: Session) -> None:
    for item in ACHIEVEMENTS:
        existing = db.execute(select(Achievement).where(Achievement.code == item["code"])).scalar_one_or_none()
        if not existing:
            db.add(Achievement(**item))
    db.flush()


def _seed_demo_content(db: Session) -> None:
    source = db.execute(
        select(ContentSource).where(ContentSource.is_demo.is_(True))
    ).scalars().first()
    if not source:
        source = ContentSource(
            name="Rayno Learn demo questions",
            owner="Rayno Learn",
            source_type="original",
            permission_status="licensed",
            permitted_actions=["display", "extract", "modification"],
            attribution="Original demo items written for Rayno Learn.",
            is_demo=True,
            notes="Demo content only. Archive before launch or replace with reviewed content.",
        )
        db.add(source)
        db.flush()

    subjects = {s.name: s for s in db.execute(select(Subject)).scalars().all()}
    chapters = {(c.subject_id, c.name): c for c in db.execute(select(Chapter)).scalars().all()}

    for demo in DEMO_QUESTIONS:
        subject = subjects.get(demo["subject"])
        if not subject:
            continue
        chapter = chapters.get((subject.id, demo["chapter"]))
        existing = db.execute(
            select(Question).where(Question.stem == demo["stem"])
        ).scalar_one_or_none()
        if existing:
            continue
        db.add(
            Question(
                subject_id=subject.id,
                chapter_id=chapter.id if chapter else None,
                stem=demo["stem"],
                difficulty=demo["difficulty"],
                options=demo["options"],
                correct_keys=demo["correct_keys"],
                explanation=demo["explanation"],
                status="approved",
                is_demo=True,
                source_id=source.id,
                source_title=source.name,
                provenance={"source_title": source.name, "extraction_method": "original"},
                created_by="seed",
            )
        )
    db.add(Announcement(
        title="Welcome to Rayno Learn",
        body="Daily practice, chapter tests and full mocks are live. Start with a 10-question practice set.",
        active=True,
    ))
    db.flush()


def _seed_admin(db: Session) -> None:
    admin = db.execute(select(Admin)).scalars().first()
    if admin:
        # Keep the seeded credential in sync so rotating ADMIN_PASSWORD is just an
        # environment change plus redeploy.
        if settings.admin_password and not verify_password(settings.admin_password, admin.password_hash):
            admin.password_hash = hash_password(settings.admin_password)
            logger.warning("Admin password rotated from ADMIN_PASSWORD for %s", admin.email)
            db.flush()
        return
    password = settings.admin_password
    generated = False
    if not password:
        password = secrets.token_urlsafe(12)
        generated = True
    telegram_id = settings.admin_ids[0] if settings.admin_ids else None
    db.add(
        Admin(
            email=settings.admin_email,
            password_hash=hash_password(password),
            name=settings.admin_name,
            role="super_admin",
            telegram_id=telegram_id,
        )
    )
    if generated:
        logger.warning("Generated admin password (set ADMIN_PASSWORD to control it): %s", password)
    db.flush()


def _seed_settings(db: Session) -> None:
    defaults = {
        "platform": {"target_exam_date": None, "min_app_version": "1.0.0"},
        "leaderboard": {"default_opt_in": False, "daily_point_cap": 150},
        "difficulty": {"min_sample": settings.difficulty_min_sample},
    }
    for key, value in defaults.items():
        if not db.get(SystemSetting, key):
            db.add(SystemSetting(key=key, value=value))
    db.flush()
