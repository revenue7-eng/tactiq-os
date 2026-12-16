#!/bin/bash
# dirty power cut = kill -9 (no TPM2_Shutdown); clean = tpm2_shutdown -c first
S=$(mktemp -d); P=2421; export TPM2TOOLS_TCTI="swtpm:host=127.0.0.1,port=$P"
up(){ swtpm socket --tpm2 --tpmstate dir=$S --server type=tcp,port=$P --ctrl type=tcp,port=$((P+1)) --flags not-need-init >/dev/null 2>&1 & PID=$!; disown; for i in $(seq 50); do tpm2_startup -c 2>/dev/null && return; sleep .1; done; echo UPFAIL; exit 1; }
cut_(){ kill -9 $PID; sleep .15; up; }
poweroff_(){ tpm2_shutdown -c; kill -9 $PID; sleep .15; up; }
cnt(){ echo $(( $(tpm2_getcap properties-variable | awk "/TPM2_PT_LOCKOUT_COUNTER/{print \$2}") )); }
lock(){ tpm2_getcap properties-variable | awk '/inLockout/{print $2}'; }
I=0x1500018
rAuth(){ tpm2_nvread $I -C $I -s 8 2>$S/e >/dev/null; r=$?; [ $r = 0 ] && echo OK || grep -o '(0x[0-9A-Fa-f]*)' $S/e | head -1; }
rPlat(){ tpm2_nvread $I -C p -s 8 2>$S/e | od -An -tx1; [ ${PIPESTATUS[0]} = 0 ] || head -2 $S/e; }
up
tpm2_dictionarylockout -s -n 32 -t 7200 -l 86400
tpm2_nvdefine $I -C p -s 8 -a "nt=bits|ppwrite|ppread|authread|platformcreate" >/dev/null; tpm2_nvsetbits $I -C p -i 0x3
echo "attrs $(tpm2_nvreadpublic $I | awk '/value: 0x[46]/{print $2}')"
echo "T0 start counter $(cnt)"
for i in 1 2 3 4 5; do cut_; done; echo "T1 5 dirty cuts, index not read: $(cnt)  (expect 0)"
for i in 1 2 3 4 5; do rAuth >/dev/null; cut_; done; echo "T2 5x authread+dirty: $(cnt)  (expect 5)"
b=$(cnt); for i in 1 2 3 4 5; do rAuth >/dev/null; poweroff_; done; echo "T3 5x authread+clean: $b -> $(cnt) (expect no growth)"
b=$(cnt); for i in 1 2 3 4 5; do rPlat >/dev/null; cut_; done; echo "T4 5x platform read+dirty: $b -> $(cnt) (expect no growth)"
n=0; while [ "$(lock)" = 0 ] && [ $n -lt 60 ]; do rAuth>/dev/null; cut_; n=$((n+1)); done
echo "T5 locked after $n more; counter $(cnt) inLockout $(lock)"
echo "T5 authread in lockout: $(rAuth) (expect 0x921)"; echo "T5 platform read in lockout: $(rPlat) (expect 03)"
tpm2_nvsetbits $I -C p -i 0x7 && echo "T5 raise in lockout: rc 0, now $(rPlat)"
tpm2_nvdefine 0x1500017 -C o -a "nt=counter|authread|authwrite" >/dev/null && echo "define stop-like counter: ok"
tpm2_nvincrement 0x1500017 -C 0x1500017 2>&1 | grep -o '(0x[0-9A-Fa-f]*)' | head -1 | sed 's/^/T6 stop counter increment in lockout: /'
tpm2_dictionarylockout -c; echo "cleared: $(cnt)"
tpm2_nvincrement 0x1500017 -C 0x1500017
for i in 1 2 3; do tpm2_nvread 0x1500017 -C 0x1500017 >/dev/null; rPlat>/dev/null; cut_; done; echo "T7 floor via platform, stop counter read, 3 dirty: $(cnt) (expect 3)"
tpm2_dictionarylockout -c
tpm2_nvdefine 0x1500020 -C o -a "nt=counter|authread|authwrite|no_da" >/dev/null; tpm2_nvincrement 0x1500020 -C 0x1500020
for i in 1 2 3; do tpm2_nvread 0x1500020 -C 0x1500020 >/dev/null; rPlat>/dev/null; cut_; done; echo "T8 same with no_da counter: $(cnt) (expect 0)"
tpm2_createek -c $S/ek.ctx -G ecc -u $S/ek.pub; tpm2_flushcontext -t
tpm2_createak -C $S/ek.ctx -c $S/ak.ctx -G ecc -g sha256 -s ecdsa >/dev/null; tpm2_flushcontext -t
H=$(tpm2_evictcontrol -C o -c $S/ak.ctx 0x81010100 | head -1); tpm2_flushcontext -t
tpm2_readpublic -c 0x81010100 | grep -A1 '^attributes'
cut_; tpm2_dictionarylockout -c; cut_; echo "before AK: $(cnt)"
for i in 1 2 3; do tpm2_quote -c 0x81010100 -l sha256:0 -q 00 -m $S/m -s $S/s >/dev/null || echo quotefail; cut_; done; echo "T9 3x quote by AK without noda + dirty: $(cnt) (expect 3)"
kill -9 $PID
