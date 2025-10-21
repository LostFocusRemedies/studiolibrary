# Copyright 2020 by Kurt Rathjen. All Rights Reserved.
#
# This library is free software: you can redistribute it and/or modify it
# under the terms of the GNU Lesser General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version. This library is distributed in the
# hope that it will be useful, but WITHOUT ANY WARRANTY; without even the
# implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# See the GNU Lesser General Public License for more details.
# You should have received a copy of the GNU Lesser General Public
# License along with this library. If not, see <http://www.gnu.org/licenses/>.

import os
import json
import logging

import maya.api.OpenMaya as om
import maya.cmds as cm

from studiolibrarymaya import baseitem

logger = logging.getLogger(__name__)


def save(path, *args, **kwargs):
    """Convenience function for saving a ConstraintItem."""
    ConstraintItem(path).save(*args, **kwargs)


def load(path, *args, **kwargs):
    """Convenience function for loading a ConstraintItem."""
    ConstraintItem(path).load(*args, **kwargs)


class ConstraintItem(baseitem.BaseItem):

    NAME = "Constraint"
    EXTENSION = ".constraint"
    ICON_PATH = os.path.join(os.path.dirname(__file__), "icons", "pose.png")

    def loadSchema(self):
        """
        Get the schema used for loading the constraint item.

        :rtype: list[dict]
        """
        return [
            {
                "name": "maintainOffset",
                "type": "bool", 
                "default": True,
                "persistent": True,
            },
        ]

    def load(self, **kwargs):
        """Load constraint from file and apply to scene."""
        # Read from file
        data_path = os.path.join(self.path(), "constraint.json")
        if not os.path.exists(data_path):
            raise RuntimeError("Constraint data file not found: {}".format(data_path))
            
        with open(data_path, 'r') as f:
            data = json.load(f)
            
        # Apply constraint 
        constraint_name = data.get("constraint", "")
        drivers = data.get("drivers", [])
        drivens = data.get("drivens", [])
        child_mat = data.get("child_matrix", [])
        relative_child_mat = data.get("relative_child_matrix", [])
        relative_driven_mat = om.MMatrix(data.get("relative_driven_matrix", []))
        
        new_drivers_mat = om.MMatrix(cm.xform(drivers[0], q=True, ws=True, matrix=True))         
        
        if not drivers or not drivens:
            cm.error("No drivers or drivens found in the file.")
            return
        
        # Check if drivers and drivens exist
        for d in drivers + drivens:
            if not cm.objExists(d):
                cm.error("Object {} does not exist in the scene.".format(d))
                return

        maintain_offset = kwargs.get("maintainOffset", True)
        
        for d in drivens:
            if maintain_offset:
                # Match the transform from the file
                new_drivens_mat = relative_driven_mat * new_drivers_mat
                cm.xform(d, ws=True, matrix=list(new_drivens_mat))

                if child_mat:
                    children = self._get_children(d)
                    if children:
                        new_child_mat = om.MMatrix(relative_child_mat) * om.MMatrix(new_drivens_mat)
                        cm.xform(children[0], ws=True, matrix=list(new_child_mat))    
            
            # Create the constraint  with mo=True
            constraint = cm.parentConstraint(drivers[0], d, mo=True)
            if constraint_name:
                try:
                    cm.rename(constraint, constraint_name)
                except:
                    pass

    def save(self, objects=None, **kwargs):
        """Save constraint data from selected objects."""
        super(ConstraintItem, self).save(**kwargs)
        
        # Get selected constraint or create from selection
        selection = cm.ls(sl=True)
        if not selection:
            raise RuntimeError("Nothing selected")
            
        # Check if we have a constraint selected
        constraint = None
        for obj in selection:
            if "Constraint" in cm.nodeType(obj):
                constraint = obj
                break
                
        if not constraint:
            # If no constraint selected, try to create one from selection
            if len(selection) >= 2:
                driver = selection[0]
                driven = selection[1]
                constraint = cm.parentConstraint(driver, driven, mo=True)[0]
            else:
                raise RuntimeError("Select a constraint or at least 2 objects to create one")
                
        # Get constraint connections using your exact logic
        drivers = list(set(cm.listConnections("{}.target".format(constraint), source=True, destination=False))) or []
        drivers = [d for d in drivers if cm.nodeType(d) in ["transform", "joint", "spaceLocator"]]
        
        drivens = list(set(cm.listConnections(constraint, source=False, destination=True))) or []
        drivens = [d for d in drivens if cm.nodeType(d) in ["transform", "joint", "spaceLocator"]]

        if not drivers or not drivens:
            raise RuntimeError("Could not find valid drivers and drivens")
            
        # Calculate matrices 
        driver_mat = cm.xform(drivers[0], q=True, ws=True, matrix=True)
        driven_mat = cm.xform(drivens[0], q=True, ws=True, matrix=True)
        relative_driven_mat = list(om.MMatrix(driven_mat) * om.MMatrix(driver_mat).inverse())
        
        # child GRP thing
        child_mat = None
        relative_child_mat = None
        if drivens[0].endswith("_GRP"): # hard coded... TODO: make generic later
            children = self._get_children(drivens[0])
            if children:
                child_mat = cm.xform(children[0], q=True, ws=True, matrix=True)
                relative_child_mat = list(om.MMatrix(driven_mat).inverse() * om.MMatrix(child_mat))
        
        # Save data using json, should probably a more standard format to studiolib
    
        data = {
            "constraint": constraint,
            "drivers": drivers,
            "drivens": drivens,
            "driven_matrix": driven_mat,
            "child_matrix": child_mat,
            "relative_driven_matrix": relative_driven_mat,
            "relative_child_matrix": relative_child_mat,
        }

        # Save to file
        data_path = os.path.join(self.path(), "constraint.json")
        with open(data_path, 'w') as f:
            json.dump(data, f, indent=4)

    def selectContent(self):
        """Select the constraint content,drivers first, then drivens."""
        data_path = os.path.join(self.path(), "constraint.json")
        if not os.path.exists(data_path):
            return
            
        with open(data_path, 'r') as f:
            data = json.load(f)
        
        drivers = data.get("drivers", [])
        drivens = data.get("drivens", [])
        
        # Select drivers first, then drivens
        selection = drivers + drivens
        selection = [obj for obj in selection if cm.objExists(obj)]
        
        # if selection:
        try: 
            cm.select(selection, r=True)
        except Exception as error:
            self.showErrorDialog("Item Error", str(error))

    def _get_children(self, node):
        """Get transform children of a node """
        if not isinstance(node, str):
            return []
        children = cm.listRelatives(node, children=True) or []
        children = [c for c in children if cm.nodeType(c) == "transform" or cm.nodeType(c) == "joint"]
        return children
