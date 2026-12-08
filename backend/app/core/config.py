from dataclasses import dataclass
from os import getenv
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[2]
GROUP = "4415"
TEACHER_NAME = "Васильев Евгений Петрович"
DEMO_ROSTER = (
    (900001, "Алексеева Мария Сергеевна"),
    (900002, "Волков Артём Андреевич"),
    (900003, "Иванова Анна Дмитриевна"),
    (900004, "Кузнецов Илья Максимович"),
    (900005, "Морозова София Павловна"),
    (900006, "Соколов Даниил Олегович"),
)


@dataclass(frozen=True)
class Settings:
    mode: str
    db_path: Path
    vk_app_id: int = 0
    vk_secret: str = ""
    teacher_vk_id: int = 0
    teacher_vk_ids: tuple[int, ...] = ()
    teacher_screen_name: str = ""
    vk_service_token: str = ""

    def validate(self) -> None:
        if self.mode not in {"demo", "vk"}:
            raise RuntimeError("APP_MODE должен быть demo или vk.")
        if self.mode == "vk" and not (self.vk_app_id > 0 and self.teacher_vk_id > 0 and self.vk_secret.strip()):
            raise RuntimeError("Для режима vk заполните VK_APP_ID, VK_APP_SECRET и TEACHER_VK_ID.")


def read_settings() -> Settings:
    load_dotenv(BACKEND / ".env")
    mode = getenv("APP_MODE", "vk")
    default_db = f"data/{'demo' if mode == 'demo' else 'attendance'}.sqlite3"
    return Settings(
        mode=mode,
        db_path=BACKEND / getenv("DB_PATH", default_db),
        vk_app_id=int(getenv("VK_APP_ID") or "0"),
        vk_secret=getenv("VK_APP_SECRET", ""),
        teacher_vk_id=int(getenv("TEACHER_VK_ID") or "0"),
        teacher_vk_ids=tuple(
            int(part)
            for part in getenv("TEACHER_VK_IDS", "").replace(";", ",").replace(" ", ",").split(",")
            if part.strip().isdigit()
        ),
        teacher_screen_name=getenv("TEACHER_VK_SCREEN_NAME", "").strip().lower(),
        vk_service_token=getenv("VK_SERVICE_TOKEN", ""),
    )
