import sqlite3
from datetime import datetime
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

mcp = FastMCP("cab")

DB_FILE = str(Path(__file__).parent / "cab.db")

# Typical distance between the city centre and the airport (dummy values)
AIRPORTS = {
    "Bengaluru": {"name": "Kempegowda International Airport (BLR)", "km": 35},
    "Delhi": {"name": "Indira Gandhi International Airport (DEL)", "km": 18},
    "Mumbai": {"name": "Chhatrapati Shivaji Maharaj International Airport (BOM)", "km": 20},
}

# Sorted cheapest to luxury: (type, seats, bags, base fare, rate per km)
CARS = [
    ("Hatchback", 3, 2, 150, 12),
    ("Sedan", 4, 3, 200, 15),
    ("SUV", 6, 5, 300, 20),
    ("Luxury", 3, 3, 600, 35),
]


def db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cab_bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_id INTEGER,
            direction TEXT NOT NULL,
            city TEXT NOT NULL,
            car_type TEXT NOT NULL,
            passenger_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            pickup TEXT NOT NULL,
            drop_off TEXT NOT NULL,
            pickup_time TEXT NOT NULL,
            passengers INTEGER NOT NULL,
            price INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'CONFIRMED'
        )""")
    return conn


def get_airport(city: str) -> dict:
    for name, a in AIRPORTS.items():
        if name.lower() == city.lower():
            return {"city": name, **a}
    raise ToolError(f"No airport cab service in {city}. Available cities: " + ", ".join(AIRPORTS))


def price_for(car, km):
    return car[3] + car[4] * km


@mcp.tool()
async def get_cab_options(city: str) -> dict:
    """Show cab options for a trip between a city and its airport.

    Returns car types from cheapest to luxury, with seats, bag space and an
    estimated price. Show ALL options to the user as a table, then ask which
    car they want. Do not book yet.

    Args:
        city: The city of the airport. For a cab TO the airport, use the flight's
              ORIGIN city. For a cab FROM the airport, use the flight's DESTINATION city.
    """
    a = get_airport(city)
    return {
        "city": a["city"],
        "airport": a["name"],
        "approx_distance_km": a["km"],
        "options": [
            {"car_type": c[0], "seats": c[1], "bags": c[2], "estimated_price": price_for(c, a["km"])}
            for c in CARS
        ],
    }


@mcp.tool()
async def book_cab(
    direction: str,
    city: str,
    car_type: str,
    passenger_name: str,
    phone: str,
    pickup_address: str,
    drop_address: str,
    pickup_time: str,
    passengers: int = 1,
    trip_id: int = 0,
) -> dict:
    """Book an airport cab. Use direction 'to_airport' or 'from_airport'.

    ONLY call this after the user has chosen a car and confirmed the pickup
    address, drop address, pickup time and price. Never guess these.

    TO the airport: city is the flight's ORIGIN city. Ask for the user's pickup
    address. Suggest a pickup time about 3.5 hours before the flight's departure
    time for a domestic flight, and let the user confirm or change it.
    The drop address is the airport.

    FROM the airport: city is the flight's DESTINATION city. The pickup address
    is the airport. Use the flight's ARRIVAL time as the pickup time. For the drop
    address, use the booked hotel's address if there is one, otherwise ask the user.

    If the cab is part of a flight trip, pass the trip_id from the flight booking.
    After booking, show the booking ID, pickup time and price.

    Args:
        direction: "to_airport" or "from_airport"
        city: City of the airport (see above)
        car_type: Hatchback, Sedan, SUV or Luxury
        passenger_name: Name of the main passenger
        phone: Contact phone number for the driver
        pickup_address: Where the cab picks up (the airport for from_airport)
        drop_address: Where the cab drops off (the airport for to_airport)
        pickup_time: Date and time as YYYY-MM-DD HH:MM
        passengers: Number of passengers (default 1)
        trip_id: Trip ID from the flight booking (0 if there is no flight)
    """
    if direction not in ("to_airport", "from_airport"):
        raise ToolError("direction must be 'to_airport' or 'from_airport'.")

    a = get_airport(city)

    car = next((c for c in CARS if c[0].lower() == car_type.lower()), None)
    if car is None:
        raise ToolError("Unknown car type. Choose from: " + ", ".join(c[0] for c in CARS))
    if passengers < 1 or passengers > car[1]:
        raise ToolError(f"A {car[0]} seats {car[1]} passengers. Choose a bigger car or fewer passengers.")

    try:
        datetime.strptime(pickup_time, "%Y-%m-%d %H:%M")
    except ValueError:
        raise ToolError("pickup_time must look like 2026-12-20 14:30")

    price = price_for(car, a["km"])

    conn = db()
    cur = conn.execute(
        "INSERT INTO cab_bookings (trip_id, direction, city, car_type, passenger_name, phone, "
        "pickup, drop_off, pickup_time, passengers, price) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (trip_id or None, direction, a["city"], car[0], passenger_name, phone,
         pickup_address, drop_address, pickup_time, passengers, price),
    )
    conn.commit()
    booking_id = f"C{cur.lastrowid:03d}"
    conn.close()

    return {
        "success": True,
        "booking_id": booking_id,
        "trip_id": trip_id or None,
        "direction": direction,
        "car_type": car[0],
        "pickup": pickup_address,
        "drop": drop_address,
        "pickup_time": pickup_time,
        "passengers": passengers,
        "estimated_price": price,
        "status": "CONFIRMED",
    }


@mcp.tool()
async def cancel_cab(booking_id: str) -> str:
    """Cancel a cab booking.

    Args:
        booking_id: The cab booking ID, for example C001
    """
    try:
        row_id = int(booking_id.upper().lstrip("C"))
    except ValueError:
        raise ToolError("Booking ID should look like C001.")

    conn = db()
    row = conn.execute("SELECT * FROM cab_bookings WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        conn.close()
        raise ToolError(f"No cab booking found with ID {booking_id}.")
    if row["status"] == "CANCELLED":
        conn.close()
        return f"Cab {booking_id} is already cancelled."
    conn.execute("UPDATE cab_bookings SET status = 'CANCELLED' WHERE id = ?", (row_id,))
    conn.commit()
    conn.close()
    return f"Cancelled cab {booking_id} ({row['pickup_time']}, {row['car_type']})."


if __name__ == "__main__":
    mcp.run(transport="stdio")