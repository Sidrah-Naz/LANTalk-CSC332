"""Keep real PCAP timestamps, frame lengths, Ethernet/IP/transport headers.
This is explicitly a truncated copy for public review, not the original.
Only accepts classic Ethernet PCAP from the isolated virtual G05 lab.
"""
import struct,sys
from pathlib import Path
def cutoff(frame):
    if len(frame)<14:return len(frame)
    pos=14; typ=int.from_bytes(frame[12:14],"big")
    while typ in (0x8100,0x88a8) and len(frame)>=pos+4:
        typ=int.from_bytes(frame[pos+2:pos+4],"big");pos+=4
    if typ==0x0806: return min(len(frame),pos+28)
    if typ!=0x0800 or len(frame)<pos+20:return pos
    ip=pos; ihl=(frame[ip]&15)*4
    if ihl<20 or len(frame)<ip+ihl:return pos
    pos+=ihl;proto=frame[ip+9]
    if int.from_bytes(frame[ip+6:ip+8],"big")&0x1fff:return pos
    if proto==6 and len(frame)>=pos+20:
        size=(frame[pos+12]>>4)*4
        return min(len(frame),pos+max(20,size))
    if proto in (1,17): return min(len(frame),pos+8)
    return pos
def truncate(src,dst):
    data=src.read_bytes()
    magic=data[:4]; endian="<" if magic in (b"\xd4\xc3\xb2\xa1",b"\x4d\x3c\xb2\xa1") else ">"
    if magic not in (b"\xd4\xc3\xb2\xa1",b"\xa1\xb2\xc3\xd4",b"\x4d\x3c\xb2\xa1",b"\xa1\xb2\x3c\x4d"):raise ValueError(src)
    if struct.unpack_from(endian+"I",data,20)[0]!=1:raise ValueError("non Ethernet "+str(src))
    pos=24;out=bytearray(data[:24]);n=0
    while pos<len(data):
        sec,frac,cap,wire=struct.unpack_from(endian+"IIII",data,pos);pos+=16
        frame=data[pos:pos+cap];pos+=cap
        if len(frame)!=cap:raise ValueError("truncated source")
        kept=frame[:cutoff(frame)]
        out+=struct.pack(endian+"IIII",sec,frac,len(kept),wire)+kept;n+=1
    dst.write_bytes(out);return n
if __name__=="__main__":
    src=Path(sys.argv[1]);dst=Path(sys.argv[2]);print(src.name,truncate(src,dst),"frames")
