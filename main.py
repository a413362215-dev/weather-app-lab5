import csv
import datetime
from fastapi import FastAPI, Request, Depends, Form
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime
from sqlalchemy.orm import sessionmaker, declarative_base, Session
import aiohttp
import asyncio

DATABASE_URL = "sqlite:///./cities.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class City(Base):
    __tablename__ = "cities"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    temperature = Column(Float, nullable=True)
    updated_at = Column(DateTime, nullable=True)
    latitude = Column(Float)
    longitude = Column(Float)


class DefaultCity(Base):
    __tablename__ = "default_cities"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True)
    latitude = Column(Float)
    longitude = Column(Float)


Base.metadata.create_all(bind=engine)

app = FastAPI()
templates = Jinja2Templates(directory="templates")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def fetch_weather_data(session, city, db):
    url = f"https://api.open-meteo.com/v1/forecast?latitude={city.latitude}&longitude={city.longitude}&current_weather=true"
    try:
        async with session.get(url) as response:
            if response.status == 200:
                data = await response.json()
                temp = data.get("current_weather", {}).get("temperature")
                city.temperature = temp
                city.updated_at = datetime.datetime.utcnow()
                db.add(city)
    except:
        pass


@app.on_event("startup")
def startup_event():
    db = SessionLocal()
    try:
        # 检查是否已有数据，没有则导入
        if not db.query(DefaultCity).first():
            # 注意：确保 encoding="utf-8" 以防止乱码
            with open("cities.csv", "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    # --- 修改点开始 ---
                    # 你的 CSV 列名是 "city"，映射到数据库的 "name" 字段
                    city_name = row["city"]
                    lat = float(row["latitude"])
                    lon = float(row["longitude"])

                    default_city = DefaultCity(
                        name=city_name,  # 这里改成了读取 row["city"]
                        latitude=lat,
                        longitude=lon
                    )
                    db.add(default_city)

                    city = City(
                        name=city_name,  # 这里也改了
                        latitude=lat,
                        longitude=lon
                    )
                    db.add(city)
                    # --- 修改点结束 ---
            db.commit()
    except Exception as e:
        print(f"Error loading cities.csv: {e}")
    finally:
        db.close()


@app.get("/")
async def read_root(request: Request, db: Session = Depends(get_db)):
    cities = db.query(City).order_by(City.temperature.desc()).all()
    return templates.TemplateResponse("index.html", {"request": request, "cities": cities})


@app.post("/cities/update")
async def update_weather(db: Session = Depends(get_db)):
    cities = db.query(City).all()
    if not cities:
        return RedirectResponse(url="/", status_code=303)

    first_city = cities[0]
    if first_city.updated_at:
        time_diff = datetime.datetime.utcnow() - first_city.updated_at
        if time_diff.total_seconds() < 900:
            return RedirectResponse(url="/", status_code=303)

    async with aiohttp.ClientSession() as session:
        tasks = [fetch_weather_data(session, city, db) for city in cities]
        await asyncio.gather(*tasks)
        db.commit()

    return RedirectResponse(url="/", status_code=303)


@app.post("/cities/reset")
async def reset_cities(db: Session = Depends(get_db)):
    db.query(City).delete()
    default_cities = db.query(DefaultCity).all()
    for dc in default_cities:
        new_city = City(
            name=dc.name,
            latitude=dc.latitude,
            longitude=dc.longitude
        )
        db.add(new_city)
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@app.post("/cities/remove/{city_id}")
async def remove_city(city_id: int, db: Session = Depends(get_db)):
    city = db.query(City).filter(City.id == city_id).first()
    if city:
        db.delete(city)
        db.commit()
    return RedirectResponse(url="/", status_code=303)


@app.post("/cities/add")
async def add_city(name: str = Form(...), latitude: float = Form(...), longitude: float = Form(...),
                   db: Session = Depends(get_db)):
    existing = db.query(City).filter(City.name == name).first()
    if not existing:
        new_city = City(name=name, latitude=latitude, longitude=longitude)
        db.add(new_city)
        db.commit()
    return RedirectResponse(url="/", status_code=303)