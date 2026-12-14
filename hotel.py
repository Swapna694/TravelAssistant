import json
from datetime import date
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

mcp = FastMCP(
    "hotel",
    host="127.0.0.1",
    port=8001,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

# hotel_data.json must sit in the same folder as this file
DATA_FILE = Path(__file__).parent / "hotel_data.json"


# ---------- helpers ----------

#opens hotel_data.json and turns it into a Python dictionary
def load_data() -> dict[str, Any]:
    """Read the hotel data file."""
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        raise ToolError("Could not read hotel_data.json. Check that it exists and is valid JSON.")


def get_hotel(data: dict[str, Any], city: str) -> dict[str, Any]:
    for name, h in data["hotels"].items():
        if name.lower() == city.lower():
            return h
    raise ToolError(f"No hotel in {city}. Available cities: " + ", ".join(data["hotels"]))
    
# writes the dictionary back into the file. indent=2 keeps it readable, and ensure_ascii=False keeps special characters intact.
def save_data(data: dict[str, Any]) -> None:
    """Write the hotel data back to the file."""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

# convert the text date into real date
def parse_date(value: str) -> date:
    """Turn 'YYYY-MM-DD' text into a date."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolError(f"Invalid date '{value}'. Use the format YYYY-MM-DD.")

#It checks every booking for that room, skipping cancelled ones
def is_room_free(data: dict[str, Any], room_id: str, check_in: date, check_out: date) -> bool:
    """A room is free if no confirmed booking overlaps the requested dates."""
    for b in data["bookings"]:
        if b["room_id"] != room_id or b["status"] != "confirmed":
            continue
        if parse_date(b["check_in"]) < check_out and check_in < parse_date(b["check_out"]):
            return False
    return True

# turn a dictionary into one readable line, such as Room 201 (Deluxe): Rs 5500/night, sleeps 3, amenities

def format_room(room: dict[str, Any]) -> str:
    return (
        f"Room {room['id']} ({room['type']}): Rs {room['price_per_night']}/night, "
        f"sleeps {room['capacity']}, amenities: {', '.join(room['amenities'])}"
    )


def format_booking(b: dict[str, Any]) -> str:
    trip = f", trip {b['trip_id']}" if b.get("trip_id") else ""
    return (
        f"Booking {b['booking_id']}: {b['guest_name']}, room {b['room_id']}, "
        f"{b['check_in']} to {b['check_out']}, status: {b['status']}{trip}"
    )


# ---------- tools ----------

# Loads the hotel section and returns name, address, phone, timings, amenities, policies
@mcp.tool()
async def get_hotel_info(city: str) -> str:
    """Get general information about the hotel in a city: name, address, phone, check-in/out times, amenities and policies.

    Args:
        city: City of the hotel, e.g. Delhi
    """
    h = get_hotel(load_data(), city)
    return (
        f"{h['name']}\n"
        f"Address: {h['address']}\n"
        f"Phone: {h['phone']}\n"
        f"Check-in: {h['check_in_time']}, Check-out: {h['check_out_time']}\n"
        f"Amenities: {', '.join(h['amenities'])}\n"
        "Policies:\n- " + "\n- ".join(h["policies"])
    )

# Returns all rooms. If you pass a room_type, it filters, ignoring capital letters

@mcp.tool()
async def list_rooms(city: str, room_type: str = "") -> str:
    """List all rooms in a city's hotel with price, capacity and amenities.

    Args:
        city: City to list rooms for, e.g. Delhi
        room_type: Optional filter such as Standard, Deluxe, Suite or Family. Leave empty for all rooms.
    """
    rooms = [r for r in load_data()["rooms"] if r["city"].lower() == city.lower()]
    if room_type:
        rooms = [r for r in rooms if r["type"].lower() == room_type.lower()]
    if not rooms:
        return "No rooms found for that type."
    return "\n".join(format_room(r) for r in rooms)

# Parses both dates, makes sure check-out is after check-in, counts nights, keeps rooms that fit the guest count and are free, then shows each with total price

@mcp.tool()
async def check_availability(city: str, check_in: str, check_out: str, guests: int = 1) -> str:    
    """Find rooms that are free for the given dates and can fit the number of guests.
    If this follows a flight booking, use the flight's ARRIVAL date as check-in
    (it can be the day after departure). Ask how many nights they want to stay
    if they haven't said.
    The city is the flight's DESTINATION city.

    Args:
        check_in: Check-in date in YYYY-MM-DD format
        check_out: Check-out date in YYYY-MM-DD format
        guests: Number of guests (default 1)
        city: Destination city, e.g. Delhi
    """
    start, end = parse_date(check_in), parse_date(check_out)
    if end <= start:
        raise ToolError("Check-out must be after check-in.")

    data = load_data()
    nights = (end - start).days
    free = [
        r for r in data["rooms"]
        if r["city"].lower() == city.lower() and r["capacity"] >= guests and is_room_free(data, r["id"], start, end)
    ]
    if not free:
        return "No rooms are available for those dates and number of guests."

    lines = [f"{format_room(r)} | total for {nights} night(s): Rs {r['price_per_night'] * nights}" for r in free]
    return "\n".join(lines)

# Searches bookings for an ID like B001 (case-insensitive)

@mcp.tool()
async def get_booking(booking_id: str) -> str:
    """Look up a booking by its ID (for example B001).

    Args:
        booking_id: The booking ID
    """
    for b in load_data()["bookings"]:
        if b["booking_id"].lower() == booking_id.lower():
            return format_booking(b)
    raise ToolError(f"No booking found with ID {booking_id}.")

# Finds bookings where the typed name appears in the guest name, so "Sharma" works

@mcp.tool()
async def find_bookings_by_guest(guest_name: str) -> str:
    """Find all bookings for a guest. Partial names work (for example 'Sharma').

    Args:
        guest_name: Full or partial guest name
    """
    matches = [b for b in load_data()["bookings"] if guest_name.lower() in b["guest_name"].lower()]
    if not matches:
        return "No bookings found for that guest."
    return "\n".join(format_booking(b) for b in matches)

# Validates, creates, and saves a new booking
@mcp.tool()
async def book_room(guest_name: str, room_id: str, check_in: str, check_out: str, trip_id: int = 0) -> str:
    """Create a new booking if the room is free for the dates.
        ONLY call this after the user has chosen a room and confirmed the dates and price.
    If this hotel follows a flight booking, pass the trip_id from that flight booking.
    After booking, ask: "Do you want an airport cab?"

    Args:
        guest_name: Name of the guest
        room_id: Room number, for example 201
        check_in: Check-in date in YYYY-MM-DD format
        check_out: Check-out date in YYYY-MM-DD format
        trip_id: Trip ID from the flight booking (0 if there is no flight)
    """
    start, end = parse_date(check_in), parse_date(check_out)
    if end <= start:
        raise ToolError("Check-out must be after check-in.")

    data = load_data()
    room = next((r for r in data["rooms"] if r["id"] == room_id), None)
    if room is None:
        raise ToolError(f"Room {room_id} does not exist.")
    if not is_room_free(data, room_id, start, end):
        raise ToolError(f"Room {room_id} is not available for those dates.")

    booking = {
        "booking_id": f"B{len(data['bookings']) + 1:03d}",
        "guest_name": guest_name,
        "room_id": room_id,
        "check_in": check_in,
        "check_out": check_out,
        "status": "confirmed",
        "trip_id": trip_id or None,
        "city": room["city"],
        
    }
    data["bookings"].append(booking)
    save_data(data)

    nights = (end - start).days
    total = room["price_per_night"] * nights
    return (
        f"Booked! {format_booking(booking)}. Total for {nights} night(s): Rs {total}. "
        f"Hotel: {get_hotel(data, room['city'])['name']}, {get_hotel(data, room['city'])['address']}"
    )
# Finds the booking and changes its status to cancelled

@mcp.tool()
async def cancel_booking(booking_id: str) -> str:
    """Cancel an existing booking.

    Args:
        booking_id: The booking ID to cancel, for example B001
    """
    data = load_data()
    for b in data["bookings"]:
        if b["booking_id"].lower() == booking_id.lower():
            if b["status"] == "cancelled":
                return f"Booking {b['booking_id']} is already cancelled."
            b["status"] = "cancelled"
            save_data(data)
            return f"Cancelled. {format_booking(b)}"
    raise ToolError(f"No booking found with ID {booking_id}.")


if __name__ == "__main__":
    mcp.run(transport="stdio")