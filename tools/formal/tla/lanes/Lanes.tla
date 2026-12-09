------------------------------- MODULE Lanes -------------------------------
\* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
\* Lanes, mode 1 step 3b part 2 (docs/architecture/LANES-GL-2026-11-09.ru.md, owner 09.11.2026): an independent TLA+
\* re-statement of the lanes model of tools/formal/model.py (option --lanes N, functions lane_steps / lanes_run).
\* N GL lanes beside the pair, lane 1 managed by the dispatcher (option lanes_auto), one supervisor program counter for
\* the pair's pass and the lane apply (both run inside the control lock: the dispatcher mutex), the lane journal on
\* flash, a crash and a power cut at every step, the supervisor start (lane resume before the pair compares its journal).
\* A lane's router state is <<first protocol, server, enable flag of protocol 2>>; NONE = <<0,0,0>> (no state).
\* tools/formal/tla/lanes/lanes_tlc.py runs TLC and compares the number of distinct states with model.py exactly.
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS N, Faults, Foreign, Managed, Owner   \* Managed (step 4): the first Managed lanes are managed; Owner: the owner's Stop

VARIABLES pc, req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, wan, auto, stopreq, rl, jl
vars == <<pc, req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, wan, auto, stopreq, rl, jl>>

NONE == <<0, 0, 0>>
Open == {"APPLYING", "VERIFYING", "ROLLING-BACK"}
Idle == <<"IDLE">>

Init ==
  /\ pc = Idle /\ req = "-" /\ jr = "NONE" /\ jk = "-" /\ lc = FALSE
  /\ rt = [i \in 1..N |-> IF i = 1 THEN <<1, 0, 0>> ELSE <<1, 0, 1>>]
  /\ st = NONE /\ ss = rt /\ orig = NONE /\ plan = NONE /\ verified = FALSE /\ fe = FALSE
  /\ up = [i \in 1..N |-> <<TRUE, TRUE>>] /\ pup = TRUE /\ wan = TRUE /\ auto = TRUE /\ stopreq = FALSE /\ rl = 1 /\ jl = 1

CarryingUp(i) == up[i][rt[i][1]]
Mass == ~wan \/ ~(pup \/ \E i \in 1..N : CarryingUp(i))   \* lane_dispatch 'wan': every lane down, or the WAN

WantOne(i) ==
  IF rt[i][1] = 2 /\ up[i][1] THEN "return"
  ELSE IF ~CarryingUp(i) THEN (IF rt[i][1] = 1 /\ up[i][2] THEN "protocol" ELSE "server")
  ELSE "-"
Wanting == {i \in 1..Managed : WantOne(i) # "-"}
\* lane_dispatch.decide_all: the ONE executable decision - the first managed lane that wants an apply (priority = index)
WantLane == IF Mass \/ jr \in Open \/ jr = "FAILED" \/ pc[1] = "P" \/ Wanting = {} THEN 1 ELSE CHOOSE i \in Wanting : \A k \in Wanting : i <= k
Want == IF Mass \/ jr \in Open \/ jr = "FAILED" \/ pc[1] = "P" \/ Wanting = {} THEN "-" ELSE WantOne(WantLane)

Target(kind, i) ==
  CASE kind = "protocol" -> <<2, rt[i][2], 1>>
    [] kind = "return"   -> <<1, rt[i][2], rt[i][3]>>
    [] OTHER             -> <<rt[i][1], 1 - rt[i][2], rt[i][3]>>

SetJ(t, v) == [t EXCEPT ![jl] = v]
Committed == IF st = NONE THEN rt[jl] ELSE st

\* ---------------------------------------------------------------- environment and the monitor
EnvTunnel(i, p) == /\ (IF i <= Managed THEN TRUE ELSE p = 1)   \* an IF, not a disjunction: TLC would branch on both true disjuncts
                   /\ up' = [up EXCEPT ![i] = IF p = 1 THEN <<~up[i][1], up[i][2]>> ELSE <<up[i][1], ~up[i][2]>>]
                   /\ UNCHANGED <<pc, req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, pup, wan, auto, stopreq, rl, jl>>
EnvPair == pup' = ~pup /\ UNCHANGED <<pc, req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, wan, auto, stopreq, rl, jl>>
EnvWan == wan' = ~wan /\ UNCHANGED <<pc, req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, auto, stopreq, rl, jl>>
EnvForeign == /\ Foreign /\ pc[1] = "L" /\ ~fe /\ fe' = TRUE
              /\ UNCHANGED <<pc, req, jr, jk, lc, rt, st, ss, orig, plan, verified, up, pup, wan, auto, stopreq, rl, jl>>
Dispatch == /\ <<Want, WantLane>> # <<req, rl>> /\ req' = Want /\ rl' = WantLane
            /\ UNCHANGED <<pc, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, wan, auto, stopreq, jl>>
Crash == /\ pc # Idle /\ pc' = <<"B", 0>>
         /\ UNCHANGED <<req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, wan, auto, stopreq, rl, jl>>
Power == /\ pc # Idle /\ pc' = <<"B", 0>> /\ st' = NONE /\ req' = "-" /\ stopreq' = FALSE /\ rl' = 1
         /\ UNCHANGED <<jr, jk, lc, rt, ss, orig, plan, verified, fe, up, pup, wan, auto, jl>>
\* the owner (coordinator 09.11.2026): Stop is announced, then honoured only at rest (the control lock released)
OwnerStop == Owner /\ auto /\ ~stopreq /\ stopreq' = TRUE /\ UNCHANGED <<pc, req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, wan, auto, rl, jl>>
StopHonoured == stopreq /\ pc = Idle /\ stopreq' = FALSE /\ auto' = FALSE
                /\ UNCHANGED <<pc, req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, wan, rl, jl>>
OwnerStart == ~auto /\ ~stopreq /\ pc = Idle /\ auto' = TRUE
              /\ UNCHANGED <<pc, req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, wan, stopreq, rl, jl>>

\* ---------------------------------------------------------------- the supervisor
L0 == /\ pc = Idle /\ req # "-" /\ jr \notin Open /\ jr # "FAILED" /\ auto /\ ~stopreq
      /\ pc' = <<"L", 1>> /\ jk' = req /\ lc' = TRUE /\ orig' = rt[rl] /\ plan' = Target(req, rl) /\ verified' = FALSE /\ req' = "-"
      /\ jl' = rl /\ rl' = 1
      /\ UNCHANGED <<jr, rt, st, ss, fe, up, pup, wan, auto, stopreq>>
P0 == pc = Idle /\ pc' = <<"P", 1>> /\ UNCHANGED <<req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, wan, auto, stopreq, rl, jl>>
P1 == pc = <<"P", 1>> /\ pc' = Idle /\ UNCHANGED <<req, jr, jk, lc, rt, st, ss, orig, plan, verified, fe, up, pup, wan, auto, stopreq, rl, jl>>

Same == UNCHANGED <<req, jk, up, pup, wan, fe, orig, plan, auto, stopreq, rl, jl>>
B0a == pc = <<"B", 0>> /\ jr \in Open /\ pc' = <<"R", 1, "b">> /\ jr' = "ROLLING-BACK" /\ Same /\ UNCHANGED <<lc, rt, st, ss, verified, rl, jl>>
B0b == pc = <<"B", 0>> /\ jr \notin Open /\ pc' = <<"B", 1>> /\ Same /\ UNCHANGED <<jr, lc, rt, st, ss, verified, rl, jl>>
B1 == /\ pc = <<"B", 1>> /\ pc' = <<"B", 2>> /\ lc' = FALSE
      /\ ss' = IF lc /\ rt[jl] = orig /\ ~fe THEN rt ELSE ss
      /\ Same /\ UNCHANGED <<jr, rt, st, verified, rl, jl>>
B2 == pc = <<"B", 2>> /\ pc' = Idle /\ Same /\ UNCHANGED <<jr, lc, rt, st, ss, verified, rl, jl>>

L1a == pc = <<"L", 1>> /\ pc' = <<"L", 2>> /\ jr' = "APPLYING" /\ Same /\ UNCHANGED <<lc, rt, st, ss, verified, rl, jl>>
L1b == pc = <<"L", 1>> /\ pc' = <<"L", 9>> /\ Same /\ UNCHANGED <<jr, lc, rt, st, ss, verified, rl, jl>>
L2a == pc = <<"L", 2>> /\ pc' = <<"L", 3>> /\ st' = plan /\ Same /\ UNCHANGED <<jr, lc, rt, ss, verified, rl, jl>>
L2b == pc = <<"L", 2>> /\ pc' = <<"R", 0, "l">> /\ Same /\ UNCHANGED <<jr, lc, rt, st, ss, verified, rl, jl>>
L3 == pc = <<"L", 3>> /\ pc' = <<"L", 4>> /\ rt' = SetJ(rt, Committed) /\ st' = NONE /\ Same /\ UNCHANGED <<jr, lc, ss, verified, rl, jl>>
L4 == pc = <<"L", 4>> /\ pc' = <<"L", 5>> /\ jr' = "VERIFYING" /\ Same /\ UNCHANGED <<lc, rt, st, ss, verified, rl, jl>>
TargetUp == CASE jk = "protocol" -> up[jl][2] [] jk = "return" -> up[jl][1] [] OTHER -> TRUE
L5a == pc = <<"L", 5>> /\ ~stopreq /\ TargetUp /\ pc' = <<"L", 6>> /\ Same /\ UNCHANGED <<jr, lc, rt, st, ss, verified, rl, jl>>
L5b == pc = <<"L", 5>> /\ ~stopreq /\ pc' = <<"R", 0, "l">> /\ Same /\ UNCHANGED <<jr, lc, rt, st, ss, verified, rl, jl>>
L5c == pc = <<"L", 5>> /\ stopreq /\ pc' = <<"R", 0, "l">> /\ Same /\ UNCHANGED <<jr, lc, rt, st, ss, verified, rl, jl>>   \* aborted by the owner
L6a == pc = <<"L", 6>> /\ fe /\ pc' = <<"R", 0, "l">> /\ Same /\ UNCHANGED <<jr, lc, rt, st, ss, verified, rl, jl>>
L6b == pc = <<"L", 6>> /\ ~fe /\ pc' = <<"L", 7>> /\ ss' = rt /\ Same /\ UNCHANGED <<jr, lc, rt, st, verified, rl, jl>>
L7 == pc = <<"L", 7>> /\ pc' = <<"L", 8>> /\ jr' = "DONE" /\ verified' = TRUE /\ Same /\ UNCHANGED <<lc, rt, st, ss, rl, jl>>
L8 == pc = <<"L", 8>> /\ pc' = Idle /\ lc' = FALSE /\ Same /\ UNCHANGED <<jr, rt, st, ss, verified, rl, jl>>
L9 == pc = <<"L", 9>> /\ pc' = Idle /\ lc' = FALSE /\ Same /\ UNCHANGED <<jr, rt, st, ss, verified, rl, jl>>

IsR(k) == pc[1] = "R" /\ pc[2] = k
R0 == IsR(0) /\ pc' = <<"R", 1, pc[3]>> /\ jr' = "ROLLING-BACK" /\ Same /\ UNCHANGED <<lc, rt, st, ss, verified, rl, jl>>
R1a == IsR(1) /\ pc' = <<"R", 2, pc[3]>> /\ st' = orig /\ Same /\ UNCHANGED <<jr, lc, rt, ss, verified, rl, jl>>
R1b == Faults /\ IsR(1) /\ pc' = <<"R", 4, pc[3]>> /\ jr' = "FAILED" /\ Same /\ UNCHANGED <<lc, rt, st, ss, verified, rl, jl>>
R2 == IsR(2) /\ pc' = <<"R", 3, pc[3]>> /\ rt' = SetJ(rt, Committed) /\ st' = NONE /\ Same /\ UNCHANGED <<jr, lc, ss, verified, rl, jl>>
R3 == IsR(3) /\ pc' = <<"R", 4, pc[3]>> /\ jr' = "ROLLED-BACK" /\ Same /\ UNCHANGED <<lc, rt, st, ss, verified, rl, jl>>
R4b == IsR(4) /\ pc[3] = "b" /\ pc' = <<"B", 1>> /\ Same /\ UNCHANGED <<jr, lc, rt, st, ss, verified, rl, jl>>
R4l == /\ IsR(4) /\ pc[3] = "l" /\ pc' = Idle /\ lc' = FALSE
       /\ ss' = IF lc /\ rt[jl] = orig /\ ~fe THEN rt ELSE ss
       /\ Same /\ UNCHANGED <<jr, rt, st, verified, rl, jl>>

Next ==
  \/ \E i \in 1..N, p \in 1..2 : EnvTunnel(i, p)
  \/ EnvPair \/ EnvWan \/ EnvForeign \/ Dispatch \/ Crash \/ Power \/ OwnerStop \/ StopHonoured \/ OwnerStart
  \/ L0 \/ P0 \/ P1 \/ B0a \/ B0b \/ B1 \/ B2
  \/ L1a \/ L1b \/ L2a \/ L2b \/ L3 \/ L4 \/ L5a \/ L5b \/ L5c \/ L6a \/ L6b \/ L7 \/ L8 \/ L9
  \/ R0 \/ R1a \/ R1b \/ R2 \/ R3 \/ R4b \/ R4l

Spec == Init /\ [][Next]_vars

\* ---------------------------------------------------------------- properties (the names of model.py)
External == (pc = Idle /\ ~fe /\ jr # "FAILED") => ss = rt            \* LANE-EXTERNAL: the pair never sees a lane apply
Leak == \A i \in 1..N : rt[i][1] = 2 => rt[i][3] = 1                    \* LANE-LEAK: protocol 2 first only while enabled
Atomic == (pc = Idle /\ ~lc /\ orig # NONE /\ ~fe /\ jr # "FAILED")
          => (rt[jl] = orig \/ (jr = "DONE" /\ verified /\ rt[jl] = plan))   \* LANE-ATOMIC: before, or the verified after
OneApply == [][(pc = Idle /\ pc' = <<"L", 1>>) => (jr \notin Open /\ jr # "FAILED")]_vars   \* LANE-ONE-APPLY
NoMass == [][(req' # req /\ req' # "-") => ~Mass]_vars                                       \* LANE-MASS
OwnLane == [][(pc[1] \in {"L", "R"} /\ rt' # rt) => \A k \in 1..N : k # jl => rt'[k] = rt[k]]_vars   \* an apply writes only its lane
StopFirst == [][(stopreq /\ ((pc = <<"L", 5>> /\ pc' = <<"L", 6>>) \/ (pc = Idle /\ pc' = <<"L", 1>>))) => FALSE]_vars \* LANE-STOP-WAITS
=============================================================================
