"""Safety layer: permission policy, confirmation flow, secrets, audit log.

Everything here fails closed: unknown permissions block, missing
confirmation channels deny, undecryptable secret stores error loudly.
"""
