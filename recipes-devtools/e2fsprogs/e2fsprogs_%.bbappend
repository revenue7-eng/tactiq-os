# mke2fs -d (used for the root file system and both boot images) copies the
# inode flags of the source tree into the new file system. Those flags belong
# to the build host: on a container disk with project quotas every directory
# carries EXT4_PROJINHERIT_FL. Measured on 2026-12-10: the same root file
# system tree built at home and on a RunPod host gave ext4 images that differ
# in 897 directory inodes (flag 0x20000000 and the inode checksum) and so in
# the verity root hash. The images are made by the native tool; the target
# package carries the same change, which only affects mke2fs -d on the device.
FILESEXTRAPATHS:prepend:tactiq := "${THISDIR}/files:"
SRC_URI:append:tactiq = " file://0001-create_inode-do-not-copy-inode-flags-of-the-source-tree.patch"
