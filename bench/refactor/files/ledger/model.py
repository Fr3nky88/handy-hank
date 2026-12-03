from collections import namedtuple

# date: an ISO date text; cents: an int, negative for money out; source: "bank", "card" or "paypal"
Transaction = namedtuple("Transaction", "date description cents source")
