"""Modelos ORM: Tag, Sample, User, AlarmDef/Evt, TrendCurve."""
from sqlalchemy import Integer, String, Float, BigInteger, Boolean, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base


class Tag(Base):
    __tablename__ = "tag"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    path: Mapped[str] = mapped_column(String)
    datatype: Mapped[str] = mapped_column(String)
    scan_ms: Mapped[int] = mapped_column(Integer, default=500)
    deadband: Mapped[float] = mapped_column(Float, default=0.0)
    enable: Mapped[bool] = mapped_column(Boolean, default=True)
    # Ingeniería
    eu: Mapped[str] = mapped_column(String, default="")
    scale_mult: Mapped[float] = mapped_column(Float, default=1.0)
    scale_offset: Mapped[float] = mapped_column(Float, default=0.0)
    eng_min: Mapped[float] = mapped_column(Float, nullable=True)
    eng_max: Mapped[float] = mapped_column(Float, nullable=True)


class Sample(Base):
    __tablename__ = "sample"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id"))
    ts_ns: Mapped[int] = mapped_column(BigInteger)
    value_num: Mapped[float] = mapped_column(Float, nullable=True)
    value_txt: Mapped[str] = mapped_column(String, nullable=True)
    quality: Mapped[int] = mapped_column(Integer, default=192)  # Good=192


class User(Base):
    __tablename__ = "user"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String, default="")
    role: Mapped[str] = mapped_column(String, default="viewer")  # admin|operator|viewer
    hashed_password: Mapped[str] = mapped_column(String)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)


class AlarmDef(Base):
    __tablename__ = "alarm_def"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id"))
    type: Mapped[str] = mapped_column(String)  # e.g., high, low, bool_true
    threshold: Mapped[float] = mapped_column(Float, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=3)
    deadband: Mapped[float] = mapped_column(Float, default=0.0)
    enable: Mapped[bool] = mapped_column(Boolean, default=True)


class AlarmEvt(Base):
    __tablename__ = "alarm_evt"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    def_id: Mapped[int] = mapped_column(ForeignKey("alarm_def.id"))
    ts_active: Mapped[int] = mapped_column(BigInteger, nullable=True)
    ts_ack: Mapped[int] = mapped_column(BigInteger, nullable=True)
    ts_return: Mapped[int] = mapped_column(BigInteger, nullable=True)
    state: Mapped[str] = mapped_column(String, default="normal")  # normal|active|ack
    by: Mapped[str] = mapped_column(String, default="")


class TrendCurve(Base):
    __tablename__ = "trend_curve"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    color: Mapped[str] = mapped_column(String, default="#22c55e")
    conn: Mapped[str] = mapped_column(String, default="siemens")  # futuro: otros drivers
    area: Mapped[str] = mapped_column(String, default="DB")
    db: Mapped[int] = mapped_column(Integer, default=1)
    offset: Mapped[int] = mapped_column(Integer, default=0)
    size: Mapped[str] = mapped_column(String, default="REAL")
    enable: Mapped[bool] = mapped_column(Boolean, default=True)


class VisionPattern(Base):
    __tablename__ = "vision_pattern"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, default="")
    created_ns: Mapped[int] = mapped_column(BigInteger)
    img_w: Mapped[int] = mapped_column(Integer)
    img_h: Mapped[int] = mapped_column(Integer)
    bbox_x: Mapped[int] = mapped_column(Integer)
    bbox_y: Mapped[int] = mapped_column(Integer)
    bbox_w: Mapped[int] = mapped_column(Integer)
    bbox_h: Mapped[int] = mapped_column(Integer)
    params_json: Mapped[str] = mapped_column(String)  # JSON asdict(PatternParams)
    mask_png: Mapped[bytes] = mapped_column(String)  # almacenar como base64 o bytes; usamos bytes (BLOB)


class PlcTestVar(Base):
    __tablename__ = "plc_test_var"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    path: Mapped[str] = mapped_column(String)
    datatype: Mapped[str] = mapped_column(String, default="real")
    enable: Mapped[bool] = mapped_column(Boolean, default=True)
    order: Mapped[int] = mapped_column(Integer, default=0)
