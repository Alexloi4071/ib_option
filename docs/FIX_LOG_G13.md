# G-13 Web kill-switch

Web is disabled by default. Both legacy Web entry points exit before opening a port unless the operator explicitly sets `OPTION_WEB_ENABLE=1` for a local review. Mock data and fabricated recommendation generation were removed, and debug/all-interface binding was removed.

Evidence is in `output/verify/final-fix-v2/G-13.log`. No Web UI redesign or authentication implementation was attempted, consistent with V2 scope.
