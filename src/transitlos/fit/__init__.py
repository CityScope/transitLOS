"""Fitting the score to observed transit use (needs torch).

    spatial         the errors that neighbouring areas share: how likely every curve makes the shares
    evidence        the curves: speed first, then waiting, walk and mode; tests of the base share and of the reach of the service around
    relation        from level of service to transit share: a line per place, and density and census around it
    national        a country: one set of curves and one relation for all its survey units
    cities          several cities: common curves, a line for each
    cities_data     their neighbourhoods as one table
    invented        invented curves on the real services: which way of fitting finds them again
"""
