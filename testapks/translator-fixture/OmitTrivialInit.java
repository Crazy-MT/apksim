import java.nio.file.*;
import org.objectweb.asm.*;

/** Reproduce optimized DEX with an invoke-direct reference but no declared forwarding constructor. */
public class OmitTrivialInit {
  public static void main(String[] args) throws Exception {
    for (String path : args) {
      Path file = Path.of(path);
      ClassReader reader = new ClassReader(Files.readAllBytes(file));
      ClassWriter writer = new ClassWriter(0);
      reader.accept(new ClassVisitor(Opcodes.ASM9, writer) {
        @Override public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] exceptions) {
          if (name.equals("<init>") && desc.equals("()V")) return null;
          return super.visitMethod(access, name, desc, sig, exceptions);
        }
      }, 0);
      Files.write(file, writer.toByteArray());
    }
  }
}
