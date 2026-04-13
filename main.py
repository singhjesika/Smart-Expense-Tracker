from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey,
    Integer, String, create_engine, func,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship, sessionmaker

# ─── Config ───────────────────────────────────────────────────────────────────

SECRET_KEY   = os.getenv("SECRET_KEY", "change-this-in-production-please")
ALGORITHM    = "HS256"
TOKEN_EXPIRE = 60 * 24

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./expenses.db")

# ─── Database ─────────────────────────────────────────────────────────────────

engine       = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class UserModel(Base):
    __tablename__ = "users"
    id              = Column(Integer, primary_key=True, index=True)
    email           = Column(String, unique=True, index=True, nullable=False)
    full_name       = Column(String, nullable=False)
    hashed_password = Column(String, nullable=False)
    monthly_budget  = Column(Float, default=0.0)
    currency        = Column(String, default="INR")
    created_at      = Column(DateTime(timezone=True), server_default=func.now())
    expenses        = relationship("ExpenseModel", back_populates="owner", cascade="all, delete-orphan")
    budgets         = relationship("BudgetModel",  back_populates="owner", cascade="all, delete-orphan")
    alerts          = relationship("AlertModel",   back_populates="owner", cascade="all, delete-orphan")


class ExpenseModel(Base):
    __tablename__ = "expenses"
    id             = Column(Integer, primary_key=True, index=True)
    user_id        = Column(Integer, ForeignKey("users.id"), nullable=False)
    amount         = Column(Float, nullable=False)
    description    = Column(String, default="")
    category       = Column(String, default="other")
    auto_category  = Column(String, nullable=True)   # what AI suggested
    ai_confidence  = Column(String, default="low")   # high / medium / low
    date           = Column(DateTime(timezone=True), nullable=False)
    created_at     = Column(DateTime(timezone=True), server_default=func.now())
    owner          = relationship("UserModel", back_populates="expenses")


class BudgetModel(Base):
    __tablename__ = "budgets"
    id       = Column(Integer, primary_key=True, index=True)
    user_id  = Column(Integer, ForeignKey("users.id"), nullable=False)
    category = Column(String, nullable=False)
    limit    = Column(Float, nullable=False)
    year     = Column(Integer, nullable=False)
    month    = Column(Integer, nullable=False)
    owner    = relationship("UserModel", back_populates="budgets")


class AlertModel(Base):
    __tablename__ = "alerts"
    id         = Column(Integer, primary_key=True, index=True)
    user_id    = Column(Integer, ForeignKey("users.id"), nullable=False)
    message    = Column(String, nullable=False)
    category   = Column(String, nullable=False)
    spent      = Column(Float, nullable=False)
    limit      = Column(Float, nullable=False)
    is_read    = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    owner      = relationship("UserModel", back_populates="alerts")


Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ─── Auth ─────────────────────────────────────────────────────────────────────

pwd_context   = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_EXPIRE)
    return jwt.encode({"sub": str(user_id), "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> UserModel:
    err = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise err
    except JWTError:
        raise err
    user = db.query(UserModel).filter(UserModel.id == int(user_id)).first()
    if user is None:
        raise err
    return user


# ─── Categories ───────────────────────────────────────────────────────────────

class Category(str, Enum):
    food          = "food"
    transport     = "transport"
    shopping      = "shopping"
    health        = "health"
    education     = "education"
    utilities     = "utilities"
    rent          = "rent"
    entertainment = "entertainment"
    travel        = "travel"
    savings       = "savings"
    other         = "other"


# ─── Smart Categoriser ────────────────────────────────────────────────────────
#
# Each category has a list of keyword patterns.
# More specific / longer keywords score higher than short ones.
# Returns (category, confidence) where confidence is "high" | "medium" | "low".

_KEYWORD_MAP: dict[str, list[str]] = {
    "food": [
        "restaurant", "cafe", "coffee", "tea", "lunch", "dinner", "breakfast",
        "brunch", "pizza", "burger", "biryani", "swiggy", "zomato", "food",
        "snack", "grocery", "groceries", "supermarket", "vegetables", "fruits",
        "milk", "bread", "rice", "dal", "sabzi", "mess", "canteen", "bakery",
        "ice cream", "juice", "mcdonalds", "kfc", "dominos", "subway",
    ],
    "transport": [
        "uber", "ola", "rapido", "auto", "rickshaw", "taxi", "cab", "bus",
        "metro", "train", "railway", "irctc", "flight", "fuel", "petrol",
        "diesel", "cng", "parking", "toll", "transport", "travel pass",
        "monthly pass", "commute",
    ],
    "shopping": [
        "amazon", "flipkart", "myntra", "meesho", "ajio", "nykaa", "clothes",
        "shirt", "pants", "shoes", "dress", "shopping", "mall", "market",
        "purchase", "bought", "order", "delivery", "accessories", "jewellery",
        "watch", "bag", "wallet",
    ],
    "health": [
        "doctor", "hospital", "clinic", "medicine", "pharmacy", "chemist",
        "medical", "health", "gym", "fitness", "yoga", "tablet", "injection",
        "test", "blood test", "scan", "xray", "dental", "dentist", "eye",
        "spectacles", "surgery", "apollo", "max hospital", "aiims",
    ],
    "education": [
        "school", "college", "university", "tuition", "coaching", "course",
        "udemy", "coursera", "book", "books", "stationery", "notebook",
        "pen", "fees", "admission", "exam", "test fee", "education",
        "library", "subscription", "study",
    ],
    "utilities": [
        "electricity", "water bill", "gas bill", "internet", "wifi",
        "broadband", "airtel", "jio", "vi", "bsnl", "mobile recharge",
        "recharge", "dth", "tatasky", "dish tv", "maintenance", "society",
        "utility", "bill payment",
    ],
    "rent": [
        "rent", "house rent", "pg", "hostel", "flat", "apartment", "lease",
        "landlord", "room rent", "accommodation",
    ],
    "entertainment": [
        "netflix", "hotstar", "prime video", "spotify", "youtube premium",
        "movie", "cinema", "pvr", "inox", "concert", "event", "game",
        "gaming", "steam", "play", "party", "club", "bar", "pub",
        "entertainment", "outing", "picnic",
    ],
    "travel": [
        "hotel", "resort", "airbnb", "oyo", "makemytrip", "goibibo",
        "yatra", "holiday", "vacation", "trip", "tour", "sightseeing",
        "visa", "passport", "luggage", "travel insurance",
    ],
    "savings": [
        "savings", "investment", "mutual fund", "sip", "fd", "fixed deposit",
        "rd", "ppf", "nps", "insurance premium", "lic", "gold",
    ],
}


def smart_categorise(description: str) -> tuple[str, str]:
    """
    Returns (category, confidence) based on keyword matching.
    confidence: 'high' (2+ keyword hits), 'medium' (1 hit), 'low' (no match).
    """
    if not description:
        return "other", "low"

    text = description.lower()
    scores: dict[str, int] = {}

    for category, keywords in _KEYWORD_MAP.items():
        for kw in keywords:
            # Use word-boundary matching for short keywords to avoid false hits
            if len(kw) <= 4:
                pattern = r'\b' + re.escape(kw) + r'\b'
            else:
                pattern = re.escape(kw)

            if re.search(pattern, text):
                # Longer keywords are more specific — reward them
                scores[category] = scores.get(category, 0) + len(kw.split())

    if not scores:
        return "other", "low"

    best_cat  = max(scores, key=lambda c: scores[c])
    best_score = scores[best_cat]

    confidence = "high" if best_score >= 2 else "medium"
    return best_cat, confidence


# ─── Schemas ──────────────────────────────────────────────────────────────────

class RegisterIn(BaseModel):
    email:          EmailStr
    full_name:      str
    password:       str = Field(min_length=8)
    monthly_budget: float = 0.0
    currency:       str   = "INR"

class TokenOut(BaseModel):
    access_token: str
    token_type:   str = "bearer"

class UserOut(BaseModel):
    id:             int
    email:          str
    full_name:      str
    monthly_budget: float
    currency:       str
    class Config:
        from_attributes = True

class ProfileUpdate(BaseModel):
    full_name:      Optional[str]   = None
    monthly_budget: Optional[float] = None
    currency:       Optional[str]   = None

class ExpenseIn(BaseModel):
    amount:      float    = Field(gt=0)
    description: str      = ""
    category:    Optional[Category] = None   # None = let AI decide
    date:        Optional[datetime] = None

class ExpenseOut(BaseModel):
    id:            int
    amount:        float
    description:   str
    category:      str
    auto_category: Optional[str]
    ai_confidence: str
    date:          datetime
    created_at:    datetime
    class Config:
        from_attributes = True

class ExpenseUpdate(BaseModel):
    amount:      Optional[float]    = None
    description: Optional[str]      = None
    category:    Optional[Category] = None
    date:        Optional[datetime] = None

class BudgetIn(BaseModel):
    category: Category
    limit:    float = Field(gt=0)
    year:     int
    month:    int = Field(ge=1, le=12)

class BudgetOut(BaseModel):
    id:       int
    category: str
    limit:    float
    year:     int
    month:    int
    class Config:
        from_attributes = True

class AlertOut(BaseModel):
    id:         int
    message:    str
    category:   str
    spent:      float
    limit:      float
    is_read:    bool
    created_at: datetime
    class Config:
        from_attributes = True

class CategoriseIn(BaseModel):
    description: str

class CategoriseOut(BaseModel):
    description:   str
    category:      str
    confidence:    str


# ─── App ──────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Expense Tracker",
    version="3.0.0",
    description="Expense tracker with budget alerts and smart auto-categorisation.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", tags=["root"])
def root():
    return {"message": "Expense Tracker API v3", "docs": "/docs"}


# ─── Auth ─────────────────────────────────────────────────────────────────────

@app.post("/auth/register", response_model=TokenOut, tags=["auth"], status_code=201)
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    if db.query(UserModel).filter(UserModel.email == payload.email).first():
        raise HTTPException(400, "Email already registered")
    user = UserModel(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        monthly_budget=payload.monthly_budget,
        currency=payload.currency,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenOut(access_token=create_token(user.id))


@app.post("/auth/login", response_model=TokenOut, tags=["auth"])
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(UserModel).filter(UserModel.email == form.username).first()
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(401, "Incorrect email or password")
    return TokenOut(access_token=create_token(user.id))


@app.get("/auth/me", response_model=UserOut, tags=["auth"])
def me(current_user: UserModel = Depends(get_current_user)):
    return current_user


@app.patch("/auth/me", response_model=UserOut, tags=["auth"])
def update_profile(
    payload: ProfileUpdate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name      is not None: current_user.full_name      = payload.full_name
    if payload.monthly_budget is not None: current_user.monthly_budget = payload.monthly_budget
    if payload.currency       is not None: current_user.currency       = payload.currency
    db.commit()
    db.refresh(current_user)
    return current_user


# ─── Budget Alert Helper ───────────────────────────────────────────────────────

def _check_budget_and_alert(user_id: int, category: str, year: int, month: int, db: Session):
    budget = db.query(BudgetModel).filter(
        BudgetModel.user_id  == user_id,
        BudgetModel.category == category,
        BudgetModel.year     == year,
        BudgetModel.month    == month,
    ).first()
    if not budget:
        return

    spent = db.query(func.sum(ExpenseModel.amount)).filter(
        ExpenseModel.user_id  == user_id,
        ExpenseModel.category == category,
        func.strftime("%Y", ExpenseModel.date) == str(year),
        func.strftime("%m", ExpenseModel.date) == f"{month:02d}",
    ).scalar() or 0.0

    if spent >= budget.limit:
        existing = db.query(AlertModel).filter(
            AlertModel.user_id  == user_id,
            AlertModel.category == category,
            func.strftime("%Y", AlertModel.created_at) == str(year),
            func.strftime("%m", AlertModel.created_at) == f"{month:02d}",
        ).first()

        msg = (
            f"Budget exceeded for {category.title()}! "
            f"Spent \u20b9{spent:.2f} of \u20b9{budget.limit:.2f} limit."
        )
        if not existing:
            db.add(AlertModel(
                user_id=user_id, message=msg, category=category,
                spent=round(spent, 2), limit=budget.limit,
            ))
        else:
            existing.spent   = round(spent, 2)
            existing.message = msg
            existing.is_read = False
        db.commit()


# ─── Expenses ─────────────────────────────────────────────────────────────────

@app.post("/expenses", response_model=ExpenseOut, tags=["expenses"], status_code=201)
def create_expense(
    payload: ExpenseIn,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Auto-categorise from description
    ai_cat, confidence = smart_categorise(payload.description)

    # Use user-supplied category if given, otherwise use AI suggestion
    final_category = payload.category.value if payload.category else ai_cat

    date = payload.date or datetime.now(timezone.utc)
    expense = ExpenseModel(
        user_id       = current_user.id,
        amount        = payload.amount,
        description   = payload.description,
        category      = final_category,
        auto_category = ai_cat,
        ai_confidence = confidence,
        date          = date,
    )
    db.add(expense)
    db.commit()
    db.refresh(expense)
    _check_budget_and_alert(current_user.id, expense.category, date.year, date.month, db)
    return expense


@app.get("/expenses", response_model=list[ExpenseOut], tags=["expenses"])
def list_expenses(
    category: Optional[Category] = None,
    year:     Optional[int]       = None,
    month:    Optional[int]       = None,
    page:     int                 = 1,
    size:     int                 = 20,
    current_user: UserModel       = Depends(get_current_user),
    db: Session                   = Depends(get_db),
):
    query = db.query(ExpenseModel).filter(ExpenseModel.user_id == current_user.id)
    if category:
        query = query.filter(ExpenseModel.category == category.value)
    if year:
        query = query.filter(func.strftime("%Y", ExpenseModel.date) == str(year))
    if month:
        query = query.filter(func.strftime("%m", ExpenseModel.date) == f"{month:02d}")
    return query.order_by(ExpenseModel.date.desc()).offset((page - 1) * size).limit(size).all()


@app.get("/expenses/{expense_id}", response_model=ExpenseOut, tags=["expenses"])
def get_expense(
    expense_id: int,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    expense = db.query(ExpenseModel).filter(
        ExpenseModel.id      == expense_id,
        ExpenseModel.user_id == current_user.id,
    ).first()
    if not expense:
        raise HTTPException(404, "Expense not found")
    return expense


@app.patch("/expenses/{expense_id}", response_model=ExpenseOut, tags=["expenses"])
def update_expense(
    expense_id: int,
    payload: ExpenseUpdate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    expense = db.query(ExpenseModel).filter(
        ExpenseModel.id      == expense_id,
        ExpenseModel.user_id == current_user.id,
    ).first()
    if not expense:
        raise HTTPException(404, "Expense not found")
    if payload.amount      is not None: expense.amount      = payload.amount
    if payload.description is not None: expense.description = payload.description
    if payload.category    is not None: expense.category    = payload.category.value
    if payload.date        is not None: expense.date        = payload.date
    db.commit()
    db.refresh(expense)
    return expense


@app.delete("/expenses/{expense_id}", tags=["expenses"], status_code=204)
def delete_expense(
    expense_id: int,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    expense = db.query(ExpenseModel).filter(
        ExpenseModel.id      == expense_id,
        ExpenseModel.user_id == current_user.id,
    ).first()
    if not expense:
        raise HTTPException(404, "Expense not found")
    db.delete(expense)
    db.commit()


# ─── AI Categorise (standalone preview endpoint) ──────────────────────────────

@app.post("/ai/categorise", response_model=CategoriseOut, tags=["ai"])
def categorise(payload: CategoriseIn):
    """
    Preview smart categorisation without saving an expense.
    Useful for testing how the AI will categorise a description.
    """
    cat, confidence = smart_categorise(payload.description)
    return CategoriseOut(
        description=payload.description,
        category=cat,
        confidence=confidence,
    )


# ─── Budgets ──────────────────────────────────────────────────────────────────

@app.post("/budgets", response_model=BudgetOut, tags=["budgets"], status_code=201)
def set_budget(
    payload: BudgetIn,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = db.query(BudgetModel).filter(
        BudgetModel.user_id  == current_user.id,
        BudgetModel.category == payload.category.value,
        BudgetModel.year     == payload.year,
        BudgetModel.month    == payload.month,
    ).first()
    if existing:
        existing.limit = payload.limit
        db.commit()
        db.refresh(existing)
        return existing
    budget = BudgetModel(
        user_id=current_user.id, category=payload.category.value,
        limit=payload.limit, year=payload.year, month=payload.month,
    )
    db.add(budget)
    db.commit()
    db.refresh(budget)
    return budget


@app.get("/budgets", response_model=list[BudgetOut], tags=["budgets"])
def list_budgets(
    year:  int,
    month: int,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(BudgetModel).filter(
        BudgetModel.user_id == current_user.id,
        BudgetModel.year    == year,
        BudgetModel.month   == month,
    ).all()


@app.delete("/budgets/{budget_id}", tags=["budgets"], status_code=204)
def delete_budget(
    budget_id: int,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    budget = db.query(BudgetModel).filter(
        BudgetModel.id      == budget_id,
        BudgetModel.user_id == current_user.id,
    ).first()
    if not budget:
        raise HTTPException(404, "Budget not found")
    db.delete(budget)
    db.commit()


# ─── Alerts ───────────────────────────────────────────────────────────────────

@app.get("/alerts", response_model=list[AlertOut], tags=["alerts"])
def list_alerts(
    unread_only: bool = False,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(AlertModel).filter(AlertModel.user_id == current_user.id)
    if unread_only:
        query = query.filter(AlertModel.is_read == False)
    return query.order_by(AlertModel.created_at.desc()).all()


@app.patch("/alerts/{alert_id}/read", tags=["alerts"])
def mark_alert_read(
    alert_id: int,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = db.query(AlertModel).filter(
        AlertModel.id      == alert_id,
        AlertModel.user_id == current_user.id,
    ).first()
    if not alert:
        raise HTTPException(404, "Alert not found")
    alert.is_read = True
    db.commit()
    return {"status": "marked as read"}


@app.patch("/alerts/read-all", tags=["alerts"])
def mark_all_read(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(AlertModel).filter(
        AlertModel.user_id == current_user.id,
        AlertModel.is_read == False,
    ).update({"is_read": True})
    db.commit()
    return {"status": "all alerts marked as read"}


# ─── Summary ──────────────────────────────────────────────────────────────────

@app.get("/summary", tags=["summary"])
def monthly_summary(
    year:  int,
    month: int,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    expenses = db.query(ExpenseModel).filter(
        ExpenseModel.user_id == current_user.id,
        func.strftime("%Y",  ExpenseModel.date) == str(year),
        func.strftime("%m",  ExpenseModel.date) == f"{month:02d}",
    ).all()

    total = sum(e.amount for e in expenses)
    by_category: dict[str, float] = {}
    for e in expenses:
        by_category[e.category] = round(by_category.get(e.category, 0.0) + e.amount, 2)

    budgets = db.query(BudgetModel).filter(
        BudgetModel.user_id == current_user.id,
        BudgetModel.year    == year,
        BudgetModel.month   == month,
    ).all()
    budget_map = {b.category: b.limit for b in budgets}

    breakdown = []
    for cat, spent in by_category.items():
        entry = {"category": cat, "spent": spent}
        if cat in budget_map:
            entry["limit"]     = budget_map[cat]
            entry["remaining"] = round(budget_map[cat] - spent, 2)
            entry["over"]      = spent > budget_map[cat]
        breakdown.append(entry)

    return {
        "year":      year,
        "month":     month,
        "total":     round(total, 2),
        "count":     len(expenses),
        "breakdown": breakdown,
        "budget":    current_user.monthly_budget,
        "remaining": round(current_user.monthly_budget - total, 2) if current_user.monthly_budget else None,
        "currency":  current_user.currency,
    }


@app.get("/categories", tags=["summary"])
def list_categories():
    return [c.value for c in Category]


#python -m uvicorn main:app    