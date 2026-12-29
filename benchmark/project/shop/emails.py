"""Email bodies."""


def order_confirmation(name, order_id, total):
    amount = f"{total:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"
    return f"Ciao {name},\nil tuo ordine #{order_id} da {amount} è confermato."


def refund(name, order_id, total):
    amount = f"{total:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"
    return f"Ciao {name},\nabbiamo rimborsato {amount} per l'ordine #{order_id}."


def welcome(name):
    return f"Ciao {name}, benvenuto!"
