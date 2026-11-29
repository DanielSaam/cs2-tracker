# Vereinfachte Fantasie-Map aus Rechtecken (x0, y0, x1, y1) für Tests
import random
RECTS = [(-2000, -2000, -1200, 1800),   # T-Spawn-Gang links
         (-1200, 1200, 1400, 1800),     # A-Lang oben
         (900, 600, 2000, 1800),        # A-Site
         (-1200, -400, 900, 200),       # Mitte
         (900, -2000, 2000, -700),      # B-Site
         (-1200, -2000, 900, -1500),    # B-Tunnel
         (2000, -2000, 2600, 1800)]     # CT-Spawn
HOT = (1200, 900, 1700, 1400)           # Ecke auf A, an der "Dan" oft stirbt
def point(rnd, rect=None):
    x0, y0, x1, y1 = rect or rnd.choice(RECTS)
    return rnd.uniform(x0, x1), rnd.uniform(y0, y1)
