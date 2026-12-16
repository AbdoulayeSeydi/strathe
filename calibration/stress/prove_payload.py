"""
stress/prove_payload.py -- proves, symbolically, that payload.py's loaded vehicle is the same vehicle as the original plus the
payload, for every mass, position, drag, added mass, speed and attitude (PAYLOAD.md). Needs sympy.

    python stress/prove_payload.py

Two descriptions of one body:
  old   about the original centre of gravity O: every weight, buoyancy, drag and added mass at its own point, the payload's
        offset in the mass matrix
  new   about the loaded centre of gravity G = O + r: what payload.py writes and the engines integrate
With J = [[I, -[r]x], [0, I]] (so v_O = J v_G), they're the same motion exactly when
  M_old J = J^-T M_new,  f_new = J^T f_old  and  C_new(v_G) v_G = J^T C_old(v_O) v_O.
Each is reduced to zero below with every quantity a free symbol. Then the energy claims: the Coriolis force does no work, and
drag at any point, for any motion, only takes energy out.
"""
import sympy as sp


def S(a):
    return sp.Matrix([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])


def vec(n):
    return sp.Matrix(sp.symbols(f"{n}1:4", real=True))


def block(a, b, c, d):
    return sp.Matrix(sp.BlockMatrix([[a, b], [c, d]]))


def zero(name, e):
    e = sp.Matrix(e).applyfunc(lambda x: sp.simplify(sp.expand(x)))
    assert all(x == 0 for x in e), (name, e)
    print(f"proved: {name}")


def coriolis(M, v):
    P = M * v
    w, u = v[3:, 0], v[:3, 0]
    return sp.Matrix([*w.cross(P[:3, 0]), *(w.cross(P[3:, 0]) + u.cross(P[:3, 0]))])


def main():
    I, Z = sp.eye(3), sp.zeros(3)
    m0, mp = sp.symbols("m0 mp", positive=True)
    p, u, w = vec("p"), vec("u"), vec("w")           # payload position; velocity and turning rate at G
    r = mp * p / (m0 + mp)                             # the new centre of gravity
    J = block(I, -S(r), Z, I)
    H = block(I, -S(p), Z, I)                          # v at the payload = H v_O
    Io, Ip = sp.diag(*sp.symbols("I1:4")), sp.diag(*sp.symbols("k1:4"))
    A = sp.Matrix(6, 6, lambda i, j: sp.Symbol(f"a{min(i, j)}{max(i, j)}"))     # the hull's added mass, every coupling
    Ap = sp.diag(*sp.symbols("b1:4"), 0, 0, 0)
    M_old = block(m0 * I, Z, Z, Io) + A + H.T * (block(mp * I, Z, Z, Ip) + Ap) * H
    # payload.py: rigid masses about G (parallel axes, products of inertia included), each added mass moved to G
    steiner = lambda m, d: m * ((d.T * d)[0] * I - d * d.T)
    at = lambda M, d: block(I, -S(d), Z, I).T * M * block(I, -S(d), Z, I)
    M_new = block((m0 + mp) * I, Z, Z, Io + Ip + steiner(m0, -r) + steiner(mp, p - r)) + at(A, -r) + at(Ap, p - r)
    # v_O = J(-r) v_G in this file's convention: v_O = u + w x (-r)
    Jm = block(I, S(r), Z, I)
    zero("mass matrix: M_new = J^T M_old J", Jm.T * M_old * Jm - M_new)

    M = sp.Matrix(6, 6, lambda i, j: sp.Symbol(f"M{min(i, j)}{max(i, j)}"))
    rr, v = vec("r"), sp.Matrix([*u, *w])
    Jr = block(I, S(rr), Z, I)
    zero("Coriolis: C_new v_G = J^T C_old v_O, any mass matrix", coriolis(Jr.T * M * Jr, v) - Jr.T * coriolis(M, Jr * v))

    F, T, a = vec("F"), vec("T"), vec("q")
    old = sp.Matrix([*F, *(T + a.cross(F))])           # any force F at any point a, any torque T: about O
    new = sp.Matrix([*F, *(T + (a - rr).cross(F))])    # about G
    zero("forces: thrust, drag, weight and buoyancy at any point", Jr.T * old - new)

    up, W0, B0, Wp, Bp = vec("e"), *sp.symbols("W0 B0 Wp Bp", positive=True)
    b, c = vec("b"), vec("c")                          # centres of buoyancy of the vehicle and of the payload, from O
    g = (W0 + Wp) * 0
    rG = sp.Matrix(sp.symbols("g1:4"))
    weights = -W0 * (-rG).cross(up) - Wp * (p - rG).cross(up) + B0 * (b - rG).cross(up) + Bp * (c - rG).cross(up)
    P = -B0 * b + Wp * p - Bp * c + ((B0 + Bp) - (W0 + Wp)) * rG     # payload.py's P_G = P + nb * rg
    zero("righting moment: -P_G x up is every weight and buoyancy's moment about G", weights + P.cross(up))

    zero("energy: the Coriolis force does no work", sp.Matrix([(v.T * coriolis(M, v))[0]]))
    h = u + w.cross(a)                                 # drag at a point a, from that point's own velocity
    k = sp.diag(*sp.symbols("c1:4", nonnegative=True))
    D = -k * h.applyfunc(lambda x: sp.Abs(x) * x)
    power = (D.T * u)[0] + (a.cross(D).T * w)[0]
    zero("energy: a point's drag takes out exactly sum c |h|^3 >= 0", sp.Matrix([power + sum(k[i, i] * sp.Abs(h[i]) ** 3 for i in range(3))])
         .applyfunc(lambda e: e.subs({sp.Abs(h[i]) ** 3: sp.Abs(h[i]) * h[i] ** 2 for i in range(3)})))


if __name__ == "__main__":
    main()
