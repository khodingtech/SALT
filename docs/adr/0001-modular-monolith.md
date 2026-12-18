# 0001 Local modular architecture

Decision for the candidate. Keep one Python codebase and local subprocesses.
Share validation and errors now. Keep the three existing entry points and defer
package migration to v0.6. This keeps installation offline and avoids changing
the worker invocation protocol during reliability testing. The trade-off is
that operation dispatch remains duplicated until the registry is introduced.
