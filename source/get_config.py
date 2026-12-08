from dataclasses import dataclass
from os import getenv
from os.path import join, dirname, abspath
from dotenv import load_dotenv

load_dotenv(join(dirname(abspath(__file__)), '.env'))


@dataclass
class DataBase:
    name: str
    user: str
    password: str
    host: str
    port: int


@dataclass
class Config:
    db: DataBase


def get_config() -> Config:
    return Config(
        db=DataBase(
            name=getenv('DB_NAME'),
            user=getenv('DB_USER'),
            password=getenv('DB_PASSWORD'),
            host=getenv('DB_HOST'),
            port=getenv('DB_PORT')
        )
    )

config = get_config()