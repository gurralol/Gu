# Third-party material interchange

**Decision.** Validate map interchange first. [Native graph exchange](../DESIGNER_EXCHANGE.md)
already keeps editable source and frozen output together. Test one constrained
[MaterialX](https://materialx.org/) document with file textures, scalar values,
a normal conversion and a single surface definition. List unsupported nodes
and offer a baked result with its resolution.

**Coverage and dependencies.** Use a separate test environment with pinned
MaterialX, definitions and reference renderer. Keep an explicit version,
portable relative paths, texture color spaces, channel names and UDIM policy.
Compare a separate-map material, ORM material, normal convention change and
a procedural instance frozen at two parameter values. Round-trip through a
second application, compare pixels and document unsupported graph behavior.

**Native Substance files.** Adobe distinguishes [editable SBS packages and
published SBSAR archives](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/before-you-start/overview/what-is-a-substance-3d-file).
Separate any future runtime integration from authoring support. Require an
authorized documented integration, platform checks and a redistribution review
before adding dependencies. Current workflows can use artist-exported textures.

**Distribution.** The MaterialX project identifies its library as Apache 2.0.
Review the specific release, notices and shader dependencies. Keep third-party
runtimes and samples out of the default installation until cleared. Use original
graphs, include a moved-project test and fail cleanly for missing dependencies.
