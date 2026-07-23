module.exports = {
  packagerConfig: {
    asar: true,
    name: "YaverSub",
    executableName: "YaverSub",
    extraResource: ["app"]
  },
  rebuildConfig: {},
  makers: [
    {
      name: "@electron-forge/maker-squirrel",
      config: {
        name: "YaverSub"
      }
    },
    {
      name: "@electron-forge/maker-zip",
      platforms: ["darwin"]
    },
    {
      name: "@electron-forge/maker-deb",
      config: {}
    },
    {
      name: "@electron-forge/maker-rpm",
      config: {}
    }
  ],
  plugins: [
    {
      name: "@electron-forge/plugin-vite",
      config: {
        build: [
          {
            entry: "desktop/main/main.js",
            config: "vite.main.config.mjs",
            target: "main"
          },
          {
            entry: "desktop/preload/preload.js",
            config: "vite.preload.config.mjs",
            target: "preload"
          }
        ],
        renderer: [
          {
            name: "main_window",
            config: "vite.renderer.config.mjs"
          }
        ]
      }
    }
  ]
};
