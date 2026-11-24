MODULES := tklbam turnkey turnkey-letsencrypt security-updates
TARGETS := $(addsuffix .wbm.gz,$(MODULES))

all: $(TARGETS)

%.wbm.gz: FORCE
	find $* -print0 | \
		xargs -0r touch --no-dereference --date="@$${SOURCE_DATE_EPOCH:-$(shell date +%s)}"
	find $* -print0 | LC_ALL=C sort -z | \
		tar -I 'gzip -9' -cf $@ --no-recursion --null --files-from=-

clean:
	rm -f $(TARGETS)

.PHONY: all clean FORCE
FORCE:
