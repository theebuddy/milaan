"""Your own check. Milaan runs it on every invoice, after its own checks.

To report something:  add("mine", "ask", "Short title", "One sentence with the figure.", where=["total"])
Levels: "stop" (possible fraud), "ask" (someone must explain), "note" (just worth knowing).
Chapter 12 of the course shows how to write one and test it."""
from milaan.model import number


def my_check(reading, seller, add):
    pass
