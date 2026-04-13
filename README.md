# 💰 Smart Expense Tracker

A full-stack **Expense Tracker Web Application** built using **FastAPI (backend)** and **HTML, CSS, JavaScript (frontend)**.
The application allows users to manage daily expenses, set budgets, and receive alerts when spending exceeds limits, with smart automatic expense categorization.

---

## 🚀 Features

### 🔐 Authentication

* User Registration and Login
* JWT-based Authentication
* Secure Password Hashing

---

### 💸 Expense Management

* Add expenses with amount, description, category, and date
* View and filter expenses
* Delete expenses
* Track total spending

---

### 🤖 Smart Categorization

* Automatic expense category detection based on description
* Categories include:

  * Food
  * Transport
  * Shopping
  * Health
  * Education
  * Utilities
  * Rent
  * Entertainment
  * Travel
  * Savings
  * Other
* Confidence levels: High, Medium, Low

---

### 🎯 Budget Management

* Set monthly category-wise budgets
* Track spending against budget limits
* View current budget status

---

### 🔔 Alerts System

* Automatic alerts when budget limits are exceeded
* Notification system for unread alerts

---

### 📊 Dashboard and Summary

* Monthly expense overview
* Budget remaining
* Total number of expenses
* Category-wise summary

---

## 🏗️ Tech Stack

### Frontend

* HTML
* CSS
* JavaScript

### Backend

* FastAPI
* SQLAlchemy
* SQLite
* Pydantic
* JWT Authentication

---

## 📂 Project Structure

```
expense-tracker/
│
├── index.html
├── main.py
├── expenses.db
├── requirements.txt
└── README.md
```

---

## ⚙️ Installation and Setup

### 1. Clone the Repository

```
git clone https://github.com/singhjesika/Smart-Expense-Tracker.git
cd Smart-Expense-Tracker
```

### 2. Install Dependencies

```
pip install fastapi uvicorn sqlalchemy passlib python-jose
```

### 3. Run Backend Server

```
uvicorn main:app --reload
```

Open in browser:

```
http://127.0.0.1:8000/docs
```

### 4. Run Frontend

Open `index.html` in your browser.

---

## 🔌 API Endpoints

### Authentication

* POST `/auth/register` – Register a new user
* POST `/auth/login` – Login user
* GET `/auth/me` – Get user details

### Expenses

* POST `/expenses` – Add expense
* GET `/expenses` – Get all expenses
* DELETE `/expenses/{id}` – Delete expense

### Budgets

* POST `/budgets` – Set budget
* GET `/budgets` – Get budgets

### Alerts

* GET `/alerts` – Get alerts

---

## 💡 Key Highlights

* Secure authentication using JWT
* Smart automatic expense categorization
* Budget tracking and alert system
* Clean and responsive user interface
* Full-stack application with real-world use case

---

## 👩‍💻 Author

Jesika Pratap Singh

---





