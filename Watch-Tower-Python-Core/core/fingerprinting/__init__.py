"""Scope-respecting fingerprinting (Module 03).

Everything in this package is either passive (analysis of data that
was already collected through authorized channels) or an active HTTP
observation that is only ever executed after the Module 02 scope
evaluator confirmed the target is IN_SCOPE.
"""
