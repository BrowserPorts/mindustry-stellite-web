import com.badlogic.gdx.jnigen.NativeCodeGenerator;

class GenerateJni {
    public static void main(String[] args) throws Exception {
        new NativeCodeGenerator().generate(args[0], args[1], args[2]);
    }
}
