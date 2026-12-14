from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from database import create_tables, seed_flights, search_flights as db_search, book_flight as db_book

create_tables()
seed_flights()

mcp = FastMCP(
    "flights",
    host="127.0.0.1",
    port=8000,
    # Needed so requests arriving through the tunnel are accepted
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@mcp.tool()
def search_flights(origin: str, destination: str, travel_date: str) -> dict:
    """Search available flights between two cities.

    Returns several options sorted from the cheapest (Budget) to the most
    luxurious (First Class). Show ALL options to the user as a table with
    flight id, tier, airline, flight number, departure, arrival, cabin and
    price, then ask which flight they want. Do not book anything yet.

    Args:
        origin: Departure city, e.g. "Bengaluru"
        destination: Arrival city, e.g. "Delhi"
        travel_date: Travel date as YYYY-MM-DD
    """
    flights = db_search(origin, destination)
    if not flights:
        return {"found": False, "message": f"No flights found from {origin} to {destination}."}
    return {"found": True, "origin": origin, "destination": destination,
            "travel_date": travel_date, "count": len(flights), "flights": flights}


@mcp.tool()
def book_flight(flight_id: int, passenger_name: str, email: str, phone: str,
                travel_date: str, passengers: int = 1) -> dict:
    """Book a flight the user has chosen from the search results.

    ONLY call this after the user has picked a specific flight AND confirmed
    the details (flight, date, passenger name, price). If name, email or phone
    are missing, ask for them first. Never guess them.

    After a successful booking, show the PNR and trip ID, then ask:
    "Do you want to book a hotel in <destination> from <travel date>?"
    Do not book a hotel until the user says yes.

    Args:
        flight_id: The "id" of the chosen flight from search_flights
        passenger_name: Full name of the main passenger
        email: Contact email
        phone: Contact phone number
        travel_date: Travel date as YYYY-MM-DD
        passengers: Number of passengers (default 1)
    """
    if passengers < 1:
        return {"success": False, "message": "Passengers must be at least 1."}
    booking = db_book(flight_id, passenger_name, email, phone, travel_date, passengers)
    if booking is None:
        return {"success": False, "message": f"Flight {flight_id} not found."}
    return {"success": True, **booking}


if __name__ == "__main__":
    mcp.run(transport="stdio")