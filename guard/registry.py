"""Known sender IDs.

In Saudi Arabia, businesses send SMS from registered alphanumeric sender names,
so an operator can map most traffic to an organisation from the sender ID alone,
without reading the message. Telesales centres and collection agencies usually call or text from
ordinary numbers, so they appear here as known caller numbers.

All entries below are MOCK data for the demo. In production this table would come
from the operator's sender-name registry and a number-reputation list.
"""

SENDERS = {
    # utilities
    "SEC":         ("services", "Saudi Electricity / الكهرباء"),
    "NWC":         ("services", "National Water / المياه الوطنية"),
    # commerce
    "Jahez":       ("commerce", "Jahez / جاهز"),
    "HungerStation": ("commerce", "HungerStation / هنقرستيشن"),
    "noon":        ("commerce", "noon / نون"),
    "Amazon":      ("commerce", "Amazon"),
    "SMSA":        ("commerce", "SMSA Express"),
    "Careem":      ("commerce", "Careem / كريم"),
    # marketing (mock names)
    "Promo-Mall":  ("marketing", "Mall promotions / عروض المول"),
    "Offers":      ("marketing", "Daily offers / عروض يومية"),
    "MegaSale":    ("marketing", "MegaSale adverts / إعلانات ميغا سيل"),
    "Travel-Deals": ("marketing", "Travel deals / عروض سفر"),
    "Perfume-Promo": ("marketing", "Perfume promotions / عروض عطور"),
    "+966112346001": ("marketing", "Telesales centre A (mock) / مركز تسويق هاتفي أ"),
    "+966112346002": ("marketing", "Telesales centre B (mock) / مركز تسويق هاتفي ب"),
    # known collection-agency numbers (mock)
    "+966112345001": ("debt", "Collection agency A (mock) / جهة تحصيل أ"),
    "+966112345002": ("debt", "Collection agency B (mock) / جهة تحصيل ب"),
}


def lookup(sender_id: str):
    """Return (category, display_name) or None if the sender is not registered."""
    return SENDERS.get(sender_id)
