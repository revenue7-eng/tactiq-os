import sys, struct, fcntl, time, os
CHIP='/dev/gpiochip1'; OFF=13
GET_LINE=0xC250B407
SETV=0xC010B40F
GETV=0xC010B40E
FLAG_INPUT=4; FLAG_OUTPUT=8
def request(flags):
    buf=bytearray(592)
    struct.pack_into('<I', buf, 0, OFF)
    buf[256:264]=b'tpmreset'
    struct.pack_into('<Q', buf, 288, flags)
    struct.pack_into('<I', buf, 560, 1)
    cf=os.open(CHIP, os.O_RDWR)
    fcntl.ioctl(cf, GET_LINE, buf, True)
    os.close(cf)
    return struct.unpack_from('<i', buf, 588)[0]
def getval(fd):
    v=bytearray(16); struct.pack_into('<Q', v, 8, 1)
    fcntl.ioctl(fd, GETV, v, True)
    return struct.unpack_from('<Q', v, 0)[0] & 1
def setval(fd, bit):
    v=bytearray(16); struct.pack_into('<Q', v, 0, bit&1); struct.pack_into('<Q', v, 8, 1)
    fcntl.ioctl(fd, SETV, v, True)
mode=sys.argv[1]
if mode=='read':
    fd=request(FLAG_INPUT); print('resting value =', getval(fd)); os.close(fd)
elif mode=='pulse':
    fd=request(FLAG_INPUT); v0=getval(fd); os.close(fd); print('resting value =', v0)
    fd=request(FLAG_OUTPUT)
    setval(fd, 1-v0); time.sleep(0.05)
    setval(fd, v0);  time.sleep(0.05)
    os.close(fd)
    print('pulsed: asserted %d then back to %d' % (1-v0, v0))
