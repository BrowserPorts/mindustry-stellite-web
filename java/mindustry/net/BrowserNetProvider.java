package mindustry.net;

import arc.func.Cons;
import java.io.IOException;
import java.util.List;
import mindustry.net.Net.NetProvider;

public final class BrowserNetProvider implements NetProvider{
    private static IOException unavailable(){
        return new IOException("Direct multiplayer sockets are unavailable in the browser");
    }

    @Override
    public void connectClient(String ip, int port, Runnable success) throws IOException{
        throw unavailable();
    }

    @Override
    public void sendClient(Object object, boolean reliable){}

    @Override
    public void disconnectClient(){}

    @Override
    public void discoverServers(Cons<Host> callback, Runnable done){
        done.run();
    }

    @Override
    public void pingHost(String address, int port, Cons<Host> valid, Cons<Exception> failed){
        failed.get(unavailable());
    }

    @Override
    public void hostServer(int port) throws IOException{
        throw unavailable();
    }

    @Override
    public Iterable<? extends NetConnection> getConnections(){
        return List.of();
    }

    @Override
    public void closeServer(){}
}
