# jq ships pre-generated parser.c and lexer.c next to parser.y and lexer.l.
# Without maintainer mode its Makefile copies them into the build directory
# whenever parser.y or lexer.l is newer than the generated file, and compiles
# the copy instead of the file in the source tree. Which is newer depends on
# the order in which git checkout and do_patch write the files, so it changes
# from host to host. The copy is compiled from another path, the DWARF line
# table of libjq differs, and with it the build-id, the .gnu_debuglink CRC,
# the IMA and EVM signatures of the file and the verity root hash. Measured
# on 2026-12-11: the same revision at home compiled ../sources/.../lexer.c,
# on a RunPod host the copied src/lexer.c; libjq.so.1.0.4 differed in 24
# bytes (build-id and CRC only), the ext4 image in 800.
# Giving the generated files the time of their sources makes make use the
# files in the source tree on every host.
do_compile:prepend:tactiq() {
	touch -r ${S}/src/lexer.l ${S}/src/lexer.c ${S}/src/lexer.h
	touch -r ${S}/src/parser.y ${S}/src/parser.c ${S}/src/parser.h
}
