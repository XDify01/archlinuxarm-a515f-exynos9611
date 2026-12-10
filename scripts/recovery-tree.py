#!/usr/bin/env python3
"""Build a tiny recovery tree from the exact ARM64 rootfs, without copying userspace wholesale."""
import pathlib, shutil, subprocess, re, sys, os, stat
root, dst, busybox, key, init = map(pathlib.Path, sys.argv[1:])
root = root.resolve(); dst = dst.resolve()
for d in ('bin','usr/bin','usr/lib','dev','proc','sys','run','tmp','etc/dropbear','root/.ssh','mnt','newroot'):
    (dst/d).mkdir(parents=True, exist_ok=True)
for name, target in [('lib','usr/lib'),('lib64','usr/lib'),('sbin','usr/bin'),('usr/sbin','bin')]:
    (dst/name).symlink_to(target)
shutil.copy2(busybox,dst/'bin/busybox'); (dst/'bin/sh').symlink_to('busybox')
shutil.copy2(init,dst/'init'); (dst/'init').chmod(0o755)
(dst/'root').chmod(0o700); (dst/'root/.ssh').chmod(0o700); (dst/'tmp').chmod(0o1777)
shutil.copyfile(key,dst/'root/.ssh/authorized_keys'); (dst/'root/.ssh/authorized_keys').chmod(0o600)
# Valid, inaccessible password; dropbear -s disables all password auth. Avoid locked-account
# rejection on dropbear builds that check passwd/shadow before public-key authentication.
import secrets
salt=secrets.token_hex(8)
hash_=subprocess.check_output(['openssl','passwd','-6','-salt',salt,secrets.token_hex(32)],text=True).strip()
(dst/'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n')
(dst/'etc/shadow').write_text(f'root:{hash_}:0:0:99999:7:::\n'); (dst/'etc/shadow').chmod(0o600)
(dst/'etc/group').write_text('root:x:0:\n')
(dst/'etc/nsswitch.conf').write_text('passwd: files\ngroup: files\nshadow: files\nhosts: files dns\n')
(dst/'etc/shells').write_text('/bin/sh\n')
(dst/'etc/hosts').write_text('127.0.0.1 localhost\n')
# Resolve DT_NEEDED transitively against target's merged /usr, never host libraries.
seen=set()
def copy_elf(src, rel):
    if rel in seen: return
    seen.add(rel)
    real=src.resolve(strict=True)
    if not real.is_relative_to(root): raise RuntimeError(f'Target symlink escapes root: {src}')
    target=dst/rel; target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(real,target)
    header=subprocess.check_output(['readelf','-h',str(real)],text=True)
    if 'AArch64' not in header: raise RuntimeError(f'Not ARM64: {src}')
    dyn=subprocess.check_output(['readelf','-d',str(real)],text=True)
    for name in re.findall(r'\(NEEDED\).*?\[(.*?)\]',dyn):
        if '/' in name: raise RuntimeError(f'Unexpected library path: {name}')
        lib=root/'usr/lib'/name
        if not lib.exists(): raise RuntimeError(f'Missing {name} for {src}')
        copy_elf(lib,'usr/lib/'+name)
    phdr=subprocess.check_output(['readelf','-l',str(real)],text=True)
    for interp in re.findall(r'Requesting program interpreter: ([^\]]+)\]',phdr):
        if not interp.startswith(('/lib/','/lib64/','/usr/lib/')): raise RuntimeError(f'Unsupported interpreter {interp}')
        name=pathlib.Path(interp).name
        copy_elf(root/'usr/lib'/name,'usr/lib/'+name)
for b in ('dropbear','dropbearkey','sgdisk','fdisk','lsblk','blkid','blockdev','wipefs','mke2fs','e2fsck','resize2fs','tune2fs','tar','zstd','rsync','scp'):
    copy_elf(root/'usr/bin'/b,'usr/bin/'+b)
(dst/'usr/bin/mkfs.ext4').symlink_to('mke2fs')
# Essential nodes must exist before /dev gets mounted by init.
os.mknod(dst/'dev/console',stat.S_IFCHR|0o600,os.makedev(5,1))
os.mknod(dst/'dev/null',stat.S_IFCHR|0o666,os.makedev(1,3))
print(f'Recovery: copied {len(seen)} ELF files and dependency names')
