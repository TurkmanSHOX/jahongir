from pathlib import Path
import re

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from courses.models import Course
from lessons.models import Lesson, LessonContent
from tests.models import Question, Test

User = get_user_model()


class Command(BaseCommand):
    help = "Workbookdan olingan test mavzularini kurs, dars va testlarga o'zgartiradi."

    def handle(self, *args, **options):
        teacher, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@example.com",
                "first_name": "Platforma",
                "last_name": "Admin",
                "role": "admin",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            teacher.set_password("admin123")
            self.stdout.write(self.style.SUCCESS("Admin yaratildi: admin / admin123"))
        teacher.email = teacher.email or "admin@example.com"
        teacher.first_name = teacher.first_name or "Platforma"
        teacher.last_name = teacher.last_name or "Admin"
        teacher.role = "admin"
        teacher.is_staff = True
        teacher.is_superuser = True
        teacher.save()

        courses_data = self.parse_workbook()
        if not courses_data:
            self.stdout.write(self.style.ERROR("Workbookdan kurs ma'lumotlari topilmadi yoki fayl formati noto'g'ri."))
            return

        Course.objects.all().delete()
        self.stdout.write(self.style.WARNING("Oldingi kurslar va ular bilan bog'liq ma'lumotlar olib tashlandi."))

        with transaction.atomic():
            for course_index, course_data in enumerate(courses_data, start=1):
                course, _ = Course.objects.update_or_create(
                    title=course_data["title"],
                    defaults={
                        "description": course_data["description"],
                        "duration": course_data["duration"],
                        "semester": course_data["semester"],
                        "level": course_data["level"],
                        "objectives": "\n".join(course_data["objectives"]),
                        "expected_outcomes": "\n".join(course_data["outcomes"]),
                        "instructor": teacher,
                    },
                )

                for order, lesson_data in enumerate(course_data["lessons"], start=1):
                    lesson, _ = Lesson.objects.update_or_create(
                        course=course,
                        order=order,
                        defaults={
                            "title": lesson_data["title"],
                            "description": lesson_data["description"],
                            "duration": lesson_data["duration"],
                            "has_test": True,
                        },
                    )

                    LessonContent.objects.update_or_create(
                        lesson=lesson,
                        order=1,
                        defaults={
                            "title": f"{lesson.title}: asosiy mavzu",
                            "content_type": "text",
                            "content": lesson_data["content"],
                        },
                    )

                    test, _ = Test.objects.update_or_create(
                        lesson=lesson,
                        defaults={
                            "title": f"{lesson.title} testi",
                            "description": f"{lesson.title} bo'yicha qisqa tekshiruv testi.",
                            "time_limit": 15,
                            "passing_score": 70,
                            "is_active": True,
                        },
                    )
                    if lesson.test_id != test.id:
                        lesson.test = test
                        lesson.has_test = True
                        lesson.save(update_fields=["test", "has_test", "updated_at"])

                    for question_order, question in enumerate(lesson_data["questions"], start=1):
                        Question.objects.update_or_create(
                            test=test,
                            order=question_order,
                            defaults={
                                "question_text": question["question"],
                                "options": question["options"],
                                "correct_answer": question["options"][question["correct"]],
                            },
                        )

            self.stdout.write(self.style.SUCCESS(f"{course_index}. {course.title} tayyor"))

        self.stdout.write(self.style.SUCCESS("Barcha demo kurslar, darslar va testlar tayyor."))

    def parse_workbook(self):
        source_path = Path(__file__).resolve().parents[4] / "backend" / "test_source.txt"
        if not source_path.exists():
            self.stderr.write(f"Workbook fayli topilmadi: {source_path}")
            return []

        raw_text = source_path.read_text(encoding="utf-8", errors="ignore").replace("\r\n", "\n")
        heading_pattern = re.compile(r'^(#{1,2})\s*(.+)$', flags=re.MULTILINE)
        matches = list(heading_pattern.finditer(raw_text))

        current_subject = "MS Excel"
        sections = []

        for index, match in enumerate(matches):
            heading_text = match.group(2).strip()
            next_start = matches[index + 1].start() if index + 1 < len(matches) else len(raw_text)
            section_text = raw_text[match.end():next_start].strip()

            if self.is_subject_heading(heading_text) and not self.contains_questions(section_text):
                current_subject = self.infer_course(heading_text, current_subject)
                continue

            topic_title = self.parse_topic_title(heading_text)
            if topic_title is None:
                continue

            question_items = self.parse_questions(section_text)
            if not question_items:
                current_subject = self.infer_course(heading_text, current_subject)
                continue

            course_title = self.infer_course(heading_text, current_subject)
            sections.append(
                {
                    "title": topic_title,
                    "subject": course_title,
                    "content": self.extract_section_summary(section_text),
                    "questions": question_items,
                }
            )

        courses = {}
        for section in sections:
            subject = section["subject"]
            if subject not in courses:
                courses[subject] = {
                    "title": subject,
                    "description": f"{subject} bo'yicha 1-kurs ishchi dastur testlari.",
                    "duration": "12 hafta",
                    "semester": "1-kurs",
                    "level": "intermediate",
                    "objectives": [f"{subject} asosiy mavzularini o'rganish"],
                    "outcomes": [f"{subject} bo'yicha asosiy tushunchalarni egallash"],
                    "lessons": [],
                }

            courses[subject]["lessons"].append(
                {
                    "title": section["title"],
                    "description": f"{section['title']} bo'yicha test darsi.",
                    "content": section["content"],
                    "duration": "15 daqiqa",
                    "questions": section["questions"],
                }
            )

        return list(courses.values())

    def parse_topic_title(self, heading_text):
        topic_match = re.search(r'^\s*\d+\s*-\s*MAVZU:\s*(.+)$', heading_text, flags=re.IGNORECASE)
        if topic_match:
            return topic_match.group(1).strip()

        normalized = heading_text.strip()
        if normalized.upper().startswith("MA'LUMOTLAR OMBORI"):
            return "MA'LUMOTLAR OMBORI (MS ACCESS)"
        if normalized.upper().startswith("AXBOROT XAVFSIZLIGI"):
            return "AXBOROT XAVFSIZLIGI"

        return None

    def is_subject_heading(self, heading_text):
        normalized = heading_text.lower()
        return any(
            keyword in normalized
            for keyword in [
                "ma'lumotlar ombori",
                "axborot xavfsizligi",
                "kompyuter grafikasi",
                "photoshop",
                "web-sahifa",
                "web-dizayn",
                "web-sayt",
            ]
        )

    def contains_questions(self, section_text):
        return bool(re.search(r'^\*\*\d+\.', section_text, flags=re.MULTILINE))

    def infer_course(self, heading_text, current_subject="MS Excel"):
        normalized = heading_text.lower()
        if "delphi" in normalized:
            return "Delphi"
        if "photoshop" in normalized or "kompyuter grafikasi" in normalized:
            return "Photoshop"
        if "axborot xavfsizligi" in normalized:
            return "Axborot xavfsizligi"
        if "web" in normalized or "html" in normalized:
            return "Web-dizayn"
        if "access" in normalized or "ma'lumotlar ombori" in normalized or "mbbt" in normalized:
            return "MS Access"
        if "excel" in normalized:
            return "MS Excel"
        return current_subject

    def extract_section_summary(self, section_text):
        for line in section_text.splitlines():
            cleaned = line.strip()
            if cleaned and not cleaned.startswith("**") and not re.match(r'^[A-D]\)', cleaned):
                return cleaned
        return ""

    def parse_questions(self, section_text):
        lines = section_text.splitlines()
        questions = []
        current = None

        for line in lines:
            line = line.strip()
            if not line:
                continue

            question_match = re.match(r'^\*\*(\d+)\.\*\*\s*(.+)$', line)
            if question_match:
                if current is not None:
                    questions.append(current)
                current = {
                    "question": question_match.group(2).strip(),
                    "options": [],
                    "answer": None,
                }
                continue

            option_match = re.match(r'^([A-D])\)\s*(.+)$', line)
            if option_match and current is not None:
                current["options"].append(option_match.group(2).strip())
                continue

            answer_match = re.search(r'[Jј]av[^\s]*:\s*([A-D])', line, flags=re.IGNORECASE)
            if answer_match and current is not None:
                current["answer"] = answer_match.group(1).upper()
                continue

        if current is not None:
            questions.append(current)

        parsed = []
        for item in questions:
            if len(item["options"]) < 4 or item["answer"] is None:
                continue
            index = ord(item["answer"]) - ord("A")
            if 0 <= index < len(item["options"]):
                parsed.append(
                    {
                        "question": item["question"],
                        "options": item["options"],
                        "correct": index,
                    }
                )

        return parsed
