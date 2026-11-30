bl_info = {
    "name": "Color Face Islands from Palette",
    "author": "Blender Tools",
    "version": (1, 2, 0),
    "blender": (5, 0, 0),
    "location": "View3D / Outliner > Sidebar > Vertex Color",
    "description": "Assign palette colors to connected face islands",
    "category": "Mesh",
}

import bpy


def palette_has_colors(_self, palette):
    return bool(palette.colors)


def selected_collection(context):
    if context.area is None or context.area.type != "OUTLINER":
        return None
    collections = [
        item
        for item in context.selected_ids
        if isinstance(item, bpy.types.Collection)
    ]
    return collections[0] if len(collections) == 1 else None


def collection_mesh_objects(collection):
    objects = {}
    for obj in collection.all_objects:
        if obj.type == "MESH":
            objects.setdefault(obj.as_pointer(), obj)
    return list(objects.values())


def target_collection(context):
    if context.area is not None and context.area.type == "OUTLINER":
        return selected_collection(context)
    if context.scene.vertex_color_island_target == "COLLECTION":
        return context.scene.vertex_color_island_collection
    return None


def selected_mesh_objects(context):
    collection = target_collection(context)
    if (
        context.area is not None
        and context.area.type == "OUTLINER"
    ) or context.scene.vertex_color_island_target == "COLLECTION":
        return collection_mesh_objects(collection) if collection else []
    return [
        obj for obj in context.selected_objects if obj.type == "MESH"
    ]


class MESH_OT_color_islands_from_palette(bpy.types.Operator):
    """Color each edge-connected face island using the selected palette"""

    bl_idname = "mesh.color_islands_from_palette"
    bl_label = "Apply Palette to Islands"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and bool(selected_mesh_objects(context))

    def execute(self, context):
        palette = context.scene.vertex_color_island_palette

        if palette is None or not palette.colors:
            self.report({"ERROR"}, "Choose a palette containing at least one color")
            return {"CANCELLED"}

        mesh_objects = selected_mesh_objects(context)
        targets = []
        for obj in mesh_objects:
            mesh = obj.data
            if not mesh.polygons:
                continue

            color_attribute = mesh.color_attributes.active_color
            if color_attribute is not None and color_attribute.domain != "CORNER":
                self.report(
                    {"ERROR"},
                    f"Mesh '{mesh.name}' active color attribute must use the Face Corner domain",
                )
                return {"CANCELLED"}
            if color_attribute is not None and color_attribute.data_type not in {
                "FLOAT_COLOR",
                "BYTE_COLOR",
            }:
                self.report(
                    {"ERROR"},
                    f"Mesh '{mesh.name}' active color attribute must store color values",
                )
                return {"CANCELLED"}
            if color_attribute is None:
                color_attribute = next(
                    (
                        attribute
                        for attribute in mesh.color_attributes
                        if attribute.domain == "CORNER"
                        and attribute.data_type in {"FLOAT_COLOR", "BYTE_COLOR"}
                    ),
                    None,
                )
            targets.append(
                {
                    "object": obj,
                    "source_mesh": mesh,
                    "islands": find_face_islands(mesh),
                }
            )

        total_islands = sum(len(target["islands"]) for target in targets)
        if total_islands == 0:
            self.report({"WARNING"}, "The target contains no mesh faces")
            return {"CANCELLED"}

        palette_colors = [
            (color.color[0], color.color[1], color.color[2], 1.0)
            for color in palette.colors
        ]
        unique_palette_colors = []
        seen_colors = set()
        for color in palette_colors:
            color_key = tuple(round(channel * 255) for channel in color[:3])
            if color_key not in seen_colors:
                seen_colors.add(color_key)
                unique_palette_colors.append(color)

        if len(unique_palette_colors) < total_islands:
            missing_colors = total_islands - len(unique_palette_colors)
            self.report(
                {"ERROR"},
                f"Target has {total_islands} face islands but the palette has "
                f"only {len(unique_palette_colors)} distinct colors; add at "
                f"least {missing_colors} more",
            )
            return {"CANCELLED"}

        for target in targets:
            obj = target["object"]
            mesh = target["source_mesh"]
            if mesh.users > 1:
                obj.data = mesh.copy()

            mesh = obj.data
            color_attribute = mesh.color_attributes.active_color
            if color_attribute is None:
                color_attribute = next(
                    (
                        attribute
                        for attribute in mesh.color_attributes
                        if attribute.domain == "CORNER"
                        and attribute.data_type in {"FLOAT_COLOR", "BYTE_COLOR"}
                    ),
                    None,
                )
            if color_attribute is None:
                color_attribute = mesh.color_attributes.new(
                    name="IslandColors",
                    type="BYTE_COLOR",
                    domain="CORNER",
                )
            mesh.color_attributes.active_color_index = next(
                index
                for index, attribute in enumerate(mesh.color_attributes)
                if attribute == color_attribute
            )

        color_index = 0
        for target in targets:
            mesh = target["object"].data
            color_attribute = mesh.color_attributes.active_color
            for island in target["islands"]:
                color = unique_palette_colors[color_index]
                for face_index in island:
                    polygon = mesh.polygons[face_index]
                    for loop_index in polygon.loop_indices:
                        color_attribute.data[loop_index].color = color
                color_index += 1
            mesh.update()

        collection = target_collection(context)
        target_description = (
            f"collection '{collection.name}'"
            if collection is not None
            else f"{len(targets)} selected mesh object(s)"
        )

        self.report(
            {"INFO"},
            f"Applied '{palette.name}' to {total_islands} face island(s) "
            f"across {len(targets)} mesh object(s) in {target_description}",
        )
        return {"FINISHED"}


def find_face_islands(mesh):
    edge_faces = {}
    for polygon in mesh.polygons:
        vertices = polygon.vertices
        for index, vertex in enumerate(vertices):
            next_vertex = vertices[(index + 1) % len(vertices)]
            edge_key = (min(vertex, next_vertex), max(vertex, next_vertex))
            edge_faces.setdefault(edge_key, []).append(polygon.index)

    face_edges = [[] for _ in mesh.polygons]
    for edge_key, face_indices in edge_faces.items():
        for face_index in face_indices:
            face_edges[face_index].append(edge_key)

    unvisited_faces = set(range(len(mesh.polygons)))
    islands = []

    while unvisited_faces:
        root_face = min(unvisited_faces)
        unvisited_faces.remove(root_face)
        island_faces = [root_face]
        queue = [root_face]
        queue_index = 0

        while queue_index < len(queue):
            current_face = queue[queue_index]
            queue_index += 1
            for edge_key in face_edges[current_face]:
                for linked_face in edge_faces[edge_key]:
                    if linked_face in unvisited_faces:
                        unvisited_faces.remove(linked_face)
                        island_faces.append(linked_face)
                        queue.append(linked_face)

        islands.append(island_faces)

    return islands


class VIEW3D_PT_color_islands_from_palette(bpy.types.Panel):
    bl_label = "Face Island Colors"
    bl_idname = "VIEW3D_PT_color_islands_from_palette"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Vertex Color"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        obj = context.active_object
        mesh_objects = [
            selected_obj
            for selected_obj in context.selected_objects
            if selected_obj.type == "MESH"
        ]

        layout.prop(scene, "vertex_color_island_target", text="Target")
        layout.prop(scene, "vertex_color_island_palette", text="Palette")

        if scene.vertex_color_island_target == "COLLECTION":
            layout.prop(
                scene,
                "vertex_color_island_collection",
                text="Collection",
            )
            collection = scene.vertex_color_island_collection
            if collection is None:
                layout.label(text="Choose a collection", icon="INFO")
            else:
                collection_objects = collection_mesh_objects(collection)
                layout.label(
                    text=f"{len(collection_objects)} mesh object(s), including children"
                )
        else:
            layout.label(text=f"{len(mesh_objects)} mesh object(s) selected")
            if obj is not None and obj.type == "MESH":
                color_attribute = obj.data.color_attributes.active_color
                if color_attribute is None:
                    layout.label(
                        text="Face Corner color attribute will be selected or created",
                        icon="INFO",
                    )
                else:
                    layout.label(text=f"Active target: {color_attribute.name}")

        row = layout.row()
        has_target = (
            scene.vertex_color_island_collection is not None
            if scene.vertex_color_island_target == "COLLECTION"
            else bool(mesh_objects)
        )
        row.enabled = scene.vertex_color_island_palette is not None and has_target
        row.operator(
            MESH_OT_color_islands_from_palette.bl_idname,
            icon="COLOR",
        )


class OUTLINER_PT_color_islands_from_palette(bpy.types.Panel):
    bl_label = "Face Island Colors"
    bl_idname = "OUTLINER_PT_color_islands_from_palette"
    bl_space_type = "OUTLINER"
    bl_region_type = "UI"
    bl_category = "Vertex Color"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        collection = selected_collection(context)

        layout.prop(scene, "vertex_color_island_palette", text="Palette")
        if collection is None:
            layout.label(text="Select exactly one collection", icon="INFO")
        else:
            mesh_objects = collection_mesh_objects(collection)
            layout.label(text=collection.name, icon="OUTLINER_COLLECTION")
            layout.label(text=f"{len(mesh_objects)} mesh object(s), including children")

        row = layout.row()
        row.enabled = (
            collection is not None
            and scene.vertex_color_island_palette is not None
        )
        row.operator(
            MESH_OT_color_islands_from_palette.bl_idname,
            icon="COLOR",
        )


classes = (
    MESH_OT_color_islands_from_palette,
    VIEW3D_PT_color_islands_from_palette,
    OUTLINER_PT_color_islands_from_palette,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.vertex_color_island_target = bpy.props.EnumProperty(
        name="Target",
        description="Choose selected mesh objects or a collection",
        items=(
            ("OBJECTS", "Selected Objects", "Process selected mesh objects"),
            ("COLLECTION", "Collection", "Process a collection and its children"),
        ),
        default="OBJECTS",
    )
    bpy.types.Scene.vertex_color_island_collection = bpy.props.PointerProperty(
        name="Collection",
        description="Collection to process, including its child collections",
        type=bpy.types.Collection,
    )
    bpy.types.Scene.vertex_color_island_palette = bpy.props.PointerProperty(
        name="Palette",
        description="Palette datablock to use for face islands",
        type=bpy.types.Palette,
        poll=palette_has_colors,
    )


def unregister():
    del bpy.types.Scene.vertex_color_island_palette
    del bpy.types.Scene.vertex_color_island_collection
    del bpy.types.Scene.vertex_color_island_target
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
