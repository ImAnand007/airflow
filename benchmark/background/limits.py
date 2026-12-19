SAMPLE_INTERVAL_IN_SECONDS = 0.02

# A resting hand or a trackpad's noise moves the pointer by a point or two; the agent's own
# pointer (a click, a glide, a drag) moves it by tens of points at least.
POINTER_TOLERANCE_IN_POINTS = 3.0

# An app the user declared they would switch to is excused when it comes to the front this soon
# after the declaration: the system takes a few hundred milliseconds to activate an app.
USER_SWITCH_GRACE_IN_SECONDS = 1.0

# App activations are delivered by the benchmark's main run loop, which turns every 50 ms while
# the agent works: an activation this close to a sample that already shows the app in front is
# the same change, not a second one.
ACTIVATION_SLACK_IN_SECONDS = 0.1

# The window server, the accessibility tree and the workspace see one switch a sample apart:
# a change this close to a bring-forward interval belongs to it.
BRING_FORWARD_MARGIN_IN_SECONDS = 0.1

# Past this share of samples whose front app could not be read, the witness was blind and its
# verdict cannot be trusted either way.
MAXIMUM_UNREADABLE_SHARE = 0.2

# The witness keeps watching this long after the agent returned: an app opened in the background
# can still come forward once its launch finishes.
WATCH_AFTER_AGENT_IN_SECONDS = 1.5

# How long the benchmark's own user app is given to show its window and come to the front.
USER_APP_LAUNCH_TIMEOUT_IN_SECONDS = 10.0
USER_APP_FRONT_TIMEOUT_IN_SECONDS = 3.0
