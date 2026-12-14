import random
import string
from pathlib import Path
import sqlite3

DB_NAME = str(Path(__file__).parent / "travel.db")


def get_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def create_tables():
    conn = get_connection()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS flights (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        origin TEXT NOT NULL,
        destination TEXT NOT NULL,
        airline TEXT NOT NULL,
        flight_no TEXT NOT NULL,
        dep_time TEXT NOT NULL,
        arr_time TEXT NOT NULL,
        cabin TEXT NOT NULL,
        tier TEXT NOT NULL,
        price INTEGER NOT NULL
    );

    CREATE TABLE IF NOT EXISTS trips (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        passenger_name TEXT NOT NULL,
        email TEXT,
        phone TEXT,
        destination TEXT,
        start_date TEXT,
        end_date TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS flight_bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trip_id INTEGER NOT NULL,
        flight_id INTEGER NOT NULL,
        pnr TEXT NOT NULL,
        travel_date TEXT NOT NULL,
        passengers INTEGER NOT NULL,
        total_price INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'CONFIRMED',
        FOREIGN KEY (trip_id) REFERENCES trips(id),
        FOREIGN KEY (flight_id) REFERENCES flights(id)
    );
    """)
    conn.commit()
    conn.close()


def seed_flights():
    conn = get_connection()
    if conn.execute("SELECT COUNT(*) FROM flights").fetchone()[0] > 0:
        conn.close()
        return  # already loaded

    # (airline, flight_no, dep, arr, cabin, tier, price)
    offers = [
        ("IndiGo",      "6E-201", "06:00", "08:45", "Economy",         "Budget",   4800),
        ("Air India",   "AI-502", "09:30", "12:15", "Economy",         "Standard", 6200),
        ("Vistara",     "UK-814", "13:00", "15:40", "Premium Economy", "Premium",  9500),
        ("Air India",   "AI-640", "18:00", "20:45", "Business",        "Business", 18500),
        ("Singapore Airlines", "SQ-405", "21:00", "23:40", "First Class", "Luxury", 34000),
    ]
    routes = [("Bengaluru", "Delhi"), ("Delhi", "Bengaluru"),
              ("Bengaluru", "Mumbai"), ("Mumbai", "Bengaluru"),
              ("Delhi", "Mumbai"), ("Mumbai", "Delhi")]

    for origin, dest in routes:
        for airline, no, dep, arr, cabin, tier, price in offers:
            conn.execute(
                "INSERT INTO flights (origin, destination, airline, flight_no, "
                "dep_time, arr_time, cabin, tier, price) VALUES (?,?,?,?,?,?,?,?,?)",
                (origin, dest, airline, no, dep, arr, cabin, tier, price),
            )
    conn.commit()
    conn.close()


def search_flights(origin, destination):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM flights WHERE LOWER(origin)=LOWER(?) "
        "AND LOWER(destination)=LOWER(?) ORDER BY price ASC",
        (origin, destination),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def generate_pnr():
    """6-character booking code, e.g. 'K7QX2M'."""
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=6))


def book_flight(flight_id, passenger_name, email, phone, travel_date, passengers):
    conn = get_connection()

    flight = conn.execute(
        "SELECT * FROM flights WHERE id = ?", (flight_id,)
    ).fetchone()
    if flight is None:
        conn.close()
        return None

    total_price = flight["price"] * passengers
    pnr = generate_pnr()

    cur = conn.execute(
        "INSERT INTO trips (passenger_name, email, phone, destination, start_date) "
        "VALUES (?,?,?,?,?)",
        (passenger_name, email, phone, flight["destination"], travel_date),
    )
    trip_id = cur.lastrowid

    conn.execute(
        "INSERT INTO flight_bookings "
        "(trip_id, flight_id, pnr, travel_date, passengers, total_price, status) "
        "VALUES (?,?,?,?,?,?, 'CONFIRMED')",
        (trip_id, flight_id, pnr, travel_date, passengers, total_price),
    )
    conn.commit()
    conn.close()

    return {
        "trip_id": trip_id,
        "pnr": pnr,
        "status": "CONFIRMED",
        "airline": flight["airline"],
        "flight_no": flight["flight_no"],
        "cabin": flight["cabin"],
        "origin": flight["origin"],
        "destination": flight["destination"],
        "travel_date": travel_date,
        "departure_time": flight["dep_time"],
        "arrival_time": flight["arr_time"],
        "passengers": passengers,
        "total_price": total_price,
    }



if __name__ == "__main__":
    create_tables()
    seed_flights()
    print("Database ready.")
    for f in search_flights("Bengaluru", "Delhi"):
        print(f"{f['tier']:<9} {f['airline']:<20} {f['flight_no']}  "
              f"{f['dep_time']}-{f['arr_time']}  ₹{f['price']}")