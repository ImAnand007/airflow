class KeptReads:
    """App watches that hold a read from before the list moved, and would give it again."""
    def __init__(self, kept):
        self.kept = kept

    def fresh(self, pid, window=None):
        return self.kept

    def watch(self, pid):
        raise AssertionError("nothing is read through the watches here")

    def store(self, pid, snapshot, mark=None):
        raise AssertionError("nothing is read through the watches here")


def kept_before_scrolling(session, snap):
    """The session hears the front app and keeps `snap` as its last read, still good by every condition."""
    from runtime import reuse
    snap.stats[reuse.READ_UNDER] = reuse.conditions_now()
    session.watches = KeptReads(snap)
    session._listen = lambda snap, front=False: (object(), 1)
    session.reader.front = lambda: {"name": "Music", "pid": 42}
