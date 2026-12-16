package local.compat.rsa;
import javax.crypto.Cipher;
import java.security.*;
import java.util.Arrays;
public class Probe extends android.app.Activity {
 protected void onCreate(android.os.Bundle b) {
  super.onCreate(b);
  try {
   for(int bits:new int[]{2048,3072}) {
    KeyPairGenerator gen=KeyPairGenerator.getInstance("RSA");gen.initialize(bits);
    KeyPair pair=gen.generateKeyPair();
    Cipher enc=Cipher.getInstance("RSA/ECB/PKCS1Padding");
    enc.init(Cipher.ENCRYPT_MODE,pair.getPublic());
    int step=enc.getBlockSize();
    System.out.println("BLOCK_TEST bits="+bits+" step="+step);
    if(step!=bits/8-11)throw new AssertionError("invalid stride");
    Cipher dec=Cipher.getInstance("RSA/ECB/PKCS1Padding");
    dec.init(Cipher.DECRYPT_MODE,pair.getPrivate());
    byte[] src=new byte[700];new SecureRandom().nextBytes(src);
    java.io.ByteArrayOutputStream out=new java.io.ByteArrayOutputStream();
    for(int i=0;i<src.length;i+=step)
     out.write(dec.doFinal(enc.doFinal(src,i,Math.min(step,src.length-i))));
    if(!Arrays.equals(src,out.toByteArray()))throw new AssertionError("roundtrip");
    enc.init(Cipher.DECRYPT_MODE,pair.getPrivate());
    if(enc.getBlockSize()!=bits/8)throw new AssertionError("reinit");
    enc.init(Cipher.ENCRYPT_MODE,pair.getPublic(),(AlgorithmParameters)null,new SecureRandom());
    if(enc.getBlockSize()!=step)throw new AssertionError("parameters");
    enc.init(Cipher.DECRYPT_MODE,pair.getPrivate(),new SecureRandom());
    if(enc.getBlockSize()!=bits/8)throw new AssertionError("random");
   }
   if(Cipher.getInstance("AES/CBC/PKCS5Padding").getBlockSize()!=16)throw new AssertionError("AES");
   System.out.println("BLOCK_TEST PASS");
  } catch(Throwable e){System.out.println("BLOCK_TEST FAIL "+e);}
  finish();
 }
}
