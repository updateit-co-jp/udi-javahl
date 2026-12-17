// Portable smoke test for a freshly built JavaHL. Run as:
//   java -Dsubversion.native.library=<JNI> -cp svn-javahl.jar smoke/JavaHLSmoke.java <expected-version> <jni> <sandbox>
// Fails (non-zero exit) on version mismatch, if the JNI was not loaded from <jni>,
// or if a local checkout / commit / update round trip does not work.
import java.io.File;
import java.nio.file.*;
import java.util.*;
import org.apache.subversion.javahl.*;
import org.apache.subversion.javahl.callback.CommitMessageCallback;
import org.apache.subversion.javahl.types.*;

public class JavaHLSmoke {
    public static void main(String[] args) throws Exception {
        String expected = args[0];
        Path jni = Path.of(args[1]).toRealPath();
        Path sandbox = Path.of(args[2]).toRealPath();

        NativeResources.loadNativeLibrary();
        String api = NativeResources.getVersion().toString();
        String runtime = NativeResources.getRuntimeVersion().toString();
        System.out.println("JavaHL API " + api + ", libsvn runtime " + runtime);
        check(api.startsWith(expected), "API version " + api + " != " + expected);
        check(runtime.startsWith(expected), "runtime version " + runtime + " != " + expected);

        // The JNI must come from the build under test, not from a system install.
        String prop = System.getProperty("subversion.native.library");
        check(prop != null && Path.of(prop).toRealPath().equals(jni), "subversion.native.library is not " + jni);
        String needle = jni.getFileName().toString();
        boolean mapped = false;
        Path maps = Path.of("/proc/self/maps");
        if (Files.exists(maps)) {
            for (String l : Files.readAllLines(maps)) {
                if (l.contains(needle)) mapped = l.contains(jni.toString());
            }
            check(mapped, "JNI not mapped from " + jni);
        }

        File repo = sandbox.resolve("repo").toFile();
        new SVNRepos().create(repo, false, false, null, "fsfs");
        String url = repo.toURI().toString().replaceFirst("^file:/(?!/)", "file:///");
        String wc1 = sandbox.resolve("wc1").toString();
        String wc2 = sandbox.resolve("wc2").toString();
        SVNClient c = new SVNClient();
        try {
            c.checkout(url, wc1, Revision.HEAD, Revision.HEAD, Depth.infinity, false, false);
            Files.writeString(Path.of(wc1, "hello.txt"), "hello\n");
            c.add(wc1 + File.separator + "hello.txt", Depth.empty, false, false, false, false);
            c.commit(Set.of(wc1), Depth.infinity, false, false, null, null,
                     (CommitMessageCallback) items -> "smoke", null);
            c.checkout(url, wc2, Revision.HEAD, Revision.HEAD, Depth.infinity, false, false);
            check(Files.exists(Path.of(wc2, "hello.txt")), "update did not bring hello.txt");
        } finally {
            c.dispose();
        }
        System.out.println("PASS");
    }

    static void check(boolean ok, String msg) {
        if (!ok) { System.err.println("FAIL: " + msg); System.exit(1); }
    }
}
