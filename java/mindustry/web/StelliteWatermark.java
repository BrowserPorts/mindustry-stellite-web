package mindustry.web;

import arc.Core;
import arc.Events;
import arc.graphics.Texture;
import arc.graphics.Texture.TextureFilter;
import arc.graphics.g2d.TextureRegion;
import arc.scene.event.Touchable;
import arc.scene.style.TextureRegionDrawable;
import mindustry.Vars;
import mindustry.game.EventType.ClientLoadEvent;

/**
 * Stellite's title screen watermark: "Ported by" over the Stellite Games logo with the discord.gg/stellite
 * invite, as every Stellite web port carries it. The jar holds the lockup at stellite/watermark.png, rendered
 * at twice its 720p size (scripts/webport-watermark in the Stellite repository).
 *
 * It sits in the main menu's own group, ui.menuGroup, at its bottom right above the menu's corner button, below
 * the menu's dialogs, so it shows
 * on the main menu only: the menu group is hidden in play, and loading is ui.loadfrag over everything.
 *
 * A click or tap on the lockup opens the invite through Core.app.openURI, which tools/patch-arc.py sends to the
 * page: the page asks the Stellite player to open it, or opens a new tab outside the player. Only the lockup takes
 * input, so the rest of the menu works as before, and the scene gives a click on it to the lockup alone, never to
 * the menu under it
 */
public final class StelliteWatermark{
    private static final String INVITE = "https://discord.gg/stellite";

    private StelliteWatermark(){
    }

    public static void install(){
        Events.on(ClientLoadEvent.class, event -> {
            Texture texture = new Texture(Core.files.classpath("stellite/watermark.png"));
            texture.setFilter(TextureFilter.linear);
            TextureRegionDrawable drawable = new TextureRegionDrawable(new TextureRegion(texture));
            float width = texture.width / 2f;
            float height = texture.height / 2f;
            Vars.ui.menuGroup.fill(table -> {
                table.touchable = Touchable.childrenOnly;
                table.bottom().right();
                table.image(drawable).size(width, height).padBottom(44f).get().clicked(() -> Core.app.openURI(INVITE));
                table.visible(() -> Vars.state.isMenu());
            });
        });
    }
}
