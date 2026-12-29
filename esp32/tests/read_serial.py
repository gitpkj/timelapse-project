import os,sys,termios,time,fcntl
fd=os.open(sys.argv[1],os.O_RDWR|os.O_NOCTTY|os.O_NONBLOCK)
a=termios.tcgetattr(fd)
a[0]=a[1]=a[3]=0; a[2]=termios.CS8|termios.CREAD|termios.CLOCAL
a[4]=a[5]=termios.B115200
a[6][termios.VMIN]=0; a[6][termios.VTIME]=5
termios.tcsetattr(fd,termios.TCSANOW,a)
fcntl.fcntl(fd,fcntl.F_SETFL,fcntl.fcntl(fd,fcntl.F_GETFL)&~os.O_NONBLOCK)
termios.tcflush(fd,termios.TCIFLUSH)
time.sleep(1); termios.tcflush(fd,termios.TCIFLUSH)
t=time.time(); buf=b''; n=0
while time.time()-t<float(sys.argv[2]):
    d=os.read(fd,256); n+=len(d); buf+=d
    while b'\n' in buf:
        l,buf=buf.split(b'\n',1)
        print(f"{time.time()-t:5.2f} {l.decode('utf8','replace').strip()[-80:]}")
print("bytes",n)
