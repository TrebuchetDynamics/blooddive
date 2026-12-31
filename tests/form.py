#!/usr/bin/python3
"""An order form for tests/model.py. It runs inside a sandbox and needs GTK 3 for Python.

Usage: form.py DIR KIND SEED
KIND is `empty`, `wrong` (starts with other values) or `error` (the first Save loses one field and says
which). Each confirmed order becomes a line in DIR/orders, each value a field ever holds one in DIR/values,
and each key or button press one in DIR/input.
"""
import json, os, pathlib, random, sys, time

os.environ["NO_AT_BRIDGE"] = "1"  # A sandbox has no accessibility bus.
DELIVERY = ["Standard", "Express", "Pick up in store", "Evening"]
FIRST = ["Marta", "Owen", "Priya", "Tomas", "Ingrid", "Kofi", "Lucia", "Henrik"]
LAST = ["Alvarez", "Brennan", "Castellano", "Dahl", "Eriksen", "Fontaine", "Okafor", "Whitlock"]


def order(seed):
    """The values asked for. tests/model.py uses this too."""
    rng = random.Random(seed)
    return {"name": f"{rng.choice(FIRST)} {rng.choice(LAST)}", "quantity": rng.randint(2, 89), "delivery": rng.choice(DELIVERY[1:]), "gift_wrap": rng.random() < 0.5}


def main(where, kind, seed):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, Gtk

    where = pathlib.Path(where)
    asked = order(seed)
    window = Gtk.Window(title="Order")
    grid = Gtk.Grid(row_spacing=14, column_spacing=14, margin=40)
    window.add(grid)
    name, quantity = Gtk.Entry(width_chars=30), Gtk.Entry()
    quantity_error = Gtk.Label(xalign=0)
    grid.attach(quantity_error, 2, 1, 1, 1)
    delivery, wrap = Gtk.ComboBoxText(), Gtk.CheckButton(label="Gift wrap")
    for d in DELIVERY:
        delivery.append_text(d)
    delivery.set_active(0)
    save, problem = Gtk.Button(label="Save"), Gtk.Label(xalign=0)
    for row, (label, field) in enumerate([("Name", name), ("Quantity", quantity), ("Delivery", delivery), ("", wrap), ("", save), ("", problem)]):
        grid.attach(Gtk.Label(label=label, xalign=1), 0, row, 1, 1)
        grid.attach(field, 1, row, 1, 1)
    if kind == "wrong":
        name.set_text("Bernard Quill")
        quantity.set_text(str(asked["quantity"] + 7))
        wrap.set_active(not asked["gift_wrap"])
    lose = [random.Random(seed).choice(["Name", "Quantity"])] if kind == "error" else []

    def pressed(_, event):
        if event.type in (Gdk.EventType.KEY_PRESS, Gdk.EventType.BUTTON_PRESS):
            with open(where / "input", "a") as f:
                f.write(f"{time.time()}\n")
        return False

    def quantity_value():
        text = quantity.get_text().lstrip("0")
        if 1 <= len(text) <= 3 and text.isascii() and text.isdecimal():
            return int(text)

    def quantity_changed(entry):
        value = quantity_value()
        if value is not None:
            quantity_error.set_text("")
        changed("quantity", value if value is not None else entry.get_text())

    def saved(_):
        problem.set_text("")
        value = quantity_value()
        if value is None:
            quantity_error.set_text("Enter a whole number from 1 to 999")
            quantity.grab_focus()
            return
        if lose:
            field = lose.pop()
            name.set_text("") if field == "Name" else quantity.set_text("0")
            return problem.set_text(f"Not saved: {field} was not received. Enter it again.")
        got = {"name": name.get_text(), "quantity": value, "delivery": delivery.get_active_text(), "gift_wrap": wrap.get_active()}
        if not got["name"]:
            return problem.set_text("Not saved: Name and Quantity are needed.")
        ask = Gtk.MessageDialog(transient_for=window, modal=True, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE, text="Place this order?")
        ask.add_buttons("Go back", Gtk.ResponseType.CANCEL, "Place order", Gtk.ResponseType.OK)
        ask.connect("event", pressed)
        answer = ask.run()
        ask.destroy()
        if answer != Gtk.ResponseType.OK:
            return
        got["number"] = random.SystemRandom().randint(100000, 999999)
        with open(where / "orders", "a") as f:
            f.write(json.dumps(got) + "\n")
        window.remove(grid)
        done = Gtk.Label()
        done.set_markup(f"<span size='x-large'>Thank you. Your order number is {got['number']}.</span>")
        window.add(done)
        window.show_all()

    def changed(field, value):
        with open(where / "values", "a") as f:
            f.write(json.dumps({field: value}) + "\n")

    name.connect("changed", lambda e: changed("name", e.get_text()))
    quantity.connect("changed", quantity_changed)
    delivery.connect("changed", lambda e: changed("delivery", e.get_active_text()))
    window.connect("event", pressed)
    window.connect("destroy", Gtk.main_quit)
    save.connect("clicked", saved)
    window.show_all()
    Gtk.main()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]))
