`cvocd50_fixed.hex`: the fixed reference for the tests (`--ref2`, and the
REF_FIXED argument of `octa_mypatch.py`). It is CV.OCD 5.0 (= Mutant Brain 4.20)
ported to XC8 without MB-ALIGN: the plain port (commit 290cc94), the 3
BoostC shift fixes, the stuck-gate fix and the Mutant Brain DAC address (A0,
as in its v4.20 binary; the CV.OCD 5.0 source uses A6). CC BY-NC-SA 4.0, like CV.OCD.

The unfixed reference `mb420.hex` is not here (it is Hexinverter's
binary). Make it from your own copy:
`python3 tools/fwsyx.py decode BETA_FIRMWARE_MutantBrain_v420.syx tests/octa_run/mb420.hex`
